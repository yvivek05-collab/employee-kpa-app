// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { TvRedesign } from "../src/modules/monitoring/TvRedesign";
import type { ProgressData } from "../src/modules/monitoring/ActivityProgressTable";

vi.mock("recharts", () => ({
  Bar: () => null, BarChart: () => null, CartesianGrid: () => null, Cell: () => null,
  ReferenceLine: () => null, ResponsiveContainer: () => null, XAxis: () => null, YAxis: () => null,
}));

afterEach(() => { cleanup(); vi.useRealTimers(); });

describe("display unit activity controls", () => {
  it("places the greeting in the space below the project target details", () => {
    const activity = { id:"a", group:"Civil", name:"RCC", scope:10, uom:"Nos", opening:0,
      monthPlan:1, monthActual:0, fyPlan:1, fyActual:0, cumulativePlan:1, cumulativeActual:0, daily:[], monthly:[] };
    const project = { id:"p", name:"Project", scheduledFinish:null, expectedFinish:null, planned:0, actual:0,
      manpowerDaily:{}, manpowerToday:null, activities:[activity] } as ProgressData["projects"][number];
    const data = { fy:"2026-27", reportMonth:"Dec-26", months:[], projects:[project], portfolio:[], groups:[] } as ProgressData;
    render(<TvRedesign project={project} data={data} onComplete={() => {}} greeting={<div aria-label="Festival greeting">Happy Diwali!</div>}/>);
    const target = screen.getByText(/TO HIT MONTH TARGET/).closest("article")!;
    expect(within(target).getByText("Happy Diwali!")).toBeTruthy();
    expect(within(target).getByText(/Month actual/)).toBeTruthy();
  });

  it("requests a separate greeting area when the target card has too little room", () => {
    const bounds = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({width:100,height:40,top:0,left:0,right:100,bottom:40,x:0,y:0,toJSON:() => ({})});
    const activity = { id:"a", group:"Civil", name:"RCC", scope:10, uom:"Nos", opening:0,
      monthPlan:1, monthActual:0, fyPlan:1, fyActual:0, cumulativePlan:1, cumulativeActual:0, daily:[], monthly:[] };
    const project = { id:"p", name:"Project", scheduledFinish:null, expectedFinish:null, planned:0, actual:0,
      manpowerDaily:{}, manpowerToday:null, activities:[activity] } as ProgressData["projects"][number];
    const data = { fy:"2026-27", reportMonth:"Dec-26", months:[], projects:[project], portfolio:[], groups:[] } as ProgressData;
    const unavailable = vi.fn();
    render(<TvRedesign project={project} data={data} onComplete={() => {}} greeting={<div>Greeting</div>} onGreetingSpaceUnavailable={unavailable}/>);
    expect(unavailable).toHaveBeenCalled();
    bounds.mockRestore();
  });

  it("counts down to the expected finish for delayed projects and reports when it passes", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-31T18:30:00Z"));
    const project = { id:"p", name:"Delayed project", scheduledFinish:"2026-12-01", expectedFinish:"2027-01-02", delayReason:"Equipment delivery delayed", planned:0, actual:0,
      manpowerDaily:{}, manpowerToday:null, activities:[] } as ProgressData["projects"][number];
    const data = { fy:"2026-27", reportMonth:"Dec-26", months:[], projects:[project], portfolio:[], groups:[] } as ProgressData;
    const view = render(<TvRedesign project={project} data={data} onComplete={() => {}}/>);
    expect(screen.getByText(/COUNTDOWN TO SCHEDULED COMMISSIONING/)).toBeTruthy();
    expect(screen.getByText("Equipment delivery delayed")).toBeTruthy();
    expect(screen.getByText("COMMISSIONING STATUS")).toBeTruthy();
    expect(screen.getByText("● DELAYED")).toBeTruthy();
    expect(screen.getByText("EXPECTED FINISH")).toBeTruthy();
    expect(screen.getByLabelText("Countdown to expected finish").textContent).toContain("02D00H00M00S");
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.getByLabelText("Countdown to expected finish").textContent).toContain("01D23H59M59S");
    vi.setSystemTime(new Date("2027-01-02T18:30:01Z"));
    act(() => vi.advanceTimersByTime(1000));
    expect(screen.getByLabelText("Countdown to expected finish").textContent).toContain("Expected finish date passed");
    view.rerender(<TvRedesign project={{...project, expectedFinish:"2026-12-01"}} data={data} onComplete={() => {}}/>);
    expect(screen.queryByLabelText("Countdown to expected finish")).toBeNull();
    expect(screen.queryByText("Equipment delivery delayed")).toBeNull();
  });

  it("shows cumulative plan and actual as percentages of scope in the activity table", () => {
    const activity = { id:"a", group:"Design Engineering", name:"Drawings", scope:1000, uom:"Nos", opening:0,
      monthPlan:100, monthActual:53, fyPlan:800, fyActual:760, cumulativePlan:800, cumulativeActual:760, daily:[], monthly:[] };
    const project = { id:"p", name:"Project", scheduledFinish:null, expectedFinish:null, planned:0, actual:0,
      manpowerDaily:{}, manpowerToday:null, activities:[activity] } as ProgressData["projects"][number];
    const data = { fy:"2026-27", reportMonth:"Dec-26", months:[], projects:[project], portfolio:[], groups:[] } as ProgressData;
    render(<TvRedesign project={project} data={data} onComplete={() => {}}/>);
    const headings = screen.getByLabelText("Activity progress column headings");
    expect(headings.textContent).toContain("Cumulativeplan (%)");
    expect(headings.textContent).toContain("Cumulativeactual (%)");
    const table = within(screen.getByLabelText("Cumulative activity progress"));
    expect(table.getByText("80%")).toBeTruthy();
    expect(table.getByText("76%")).toBeTruthy();
    expect(table.queryByText("53%")).toBeNull();
  });

  it("pauses project switching and advances after the last activity", () => {
    vi.useFakeTimers();
    const activity = { id:"a", group:"Civil", name:"RCC", scope:10, uom:"Nos", opening:0,
      monthPlan:1, monthActual:0, fyPlan:1, fyActual:0, cumulativePlan:1, cumulativeActual:0, daily:[], monthly:[] };
    const project = { id:"p", name:"Project", scheduledFinish:null, expectedFinish:null, planned:0, actual:0,
      manpowerDaily:{}, manpowerToday:null, activities:[activity, {...activity,id:"b",name:"Piling"}] } as ProgressData["projects"][number];
    vi.setSystemTime(new Date("2026-09-19T12:00:00Z"));
    const data = { serverTime:"2026-12-15T12:00:00Z", serverReceivedAt:performance.now(), fy:"2026-27", reportMonth:"Dec-26", months:[], projects:[project], portfolio:[], groups:[] } as ProgressData;
    const complete = vi.fn();
    render(<TvRedesign project={project} data={data} onComplete={complete}/>);
    expect(screen.getByText(/REPORT · 15 Dec 2026/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", {name:"Pause activity rotation"}));
    act(() => vi.advanceTimersByTime(9000));
    expect(complete).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Activity 1 of 2")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", {name:"Resume activity rotation"}));
    act(() => vi.advanceTimersByTime(4999));
    expect(screen.getByLabelText("Activity 1 of 2")).toBeTruthy();
    act(() => vi.advanceTimersByTime(1));
    expect(screen.getByLabelText("Activity 2 of 2")).toBeTruthy();
    act(() => vi.advanceTimersByTime(5000));
    expect(complete).toHaveBeenCalledTimes(1);
  });
});
