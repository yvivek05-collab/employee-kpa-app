import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { get } from "../src/api/client";
import { download } from "../src/api/download";
import { ReportsPage } from "../src/modules/reports/Reports";

vi.mock("../src/api/client", () => ({ get: vi.fn(), errorMessage: String }));
vi.mock("../src/api/download", () => ({ download: vi.fn() }));

it("shows a report date on the PPM weekly route and shares its cutoff with exports", async () => {
  vi.mocked(get).mockImplementation(async url => url.endsWith("/catalog") ? {
    today: "2026-12-07", fy: "2026-27", fys: ["2026-27"], month: 7,
    months: ["Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec","Jan","Feb","Mar"],
    projects: [{id:"p1", name:"Test project", ongoing:true, category:"Corporate AMR", hasPlan:true}],
    reports: [{key:"weekly", title:"Weekly Report", params:["project"], projects:"corporate"}],
  } : { title:"Weekly Report", subtitle:[], tables:[] });
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/ppm/reports?r=weekly"]}>
    <ReportsPage module="ppm" />
  </MemoryRouter></QueryClientProvider>);
  const date = await screen.findByLabelText("Report date");
  await waitFor(() => expect(date).toHaveValue("2026-11-30"));
  fireEvent.change(date, {target:{value:"2026-11-15"}});
  const query = {fy:"2026-27",month:7,project_id:"p1",report_date:"2026-11-15"};
  await waitFor(() => expect(get).toHaveBeenCalledWith("/ppm/reports/weekly", query));
  fireEvent.click(screen.getByRole("button",{name:"Export PDF"}));
  expect(download).toHaveBeenCalledWith("/ppm/reports/weekly","Weekly_Report.pdf",{...query,format:"pdf"});
});
