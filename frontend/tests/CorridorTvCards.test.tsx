// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const state = vi.hoisted(() => ({ pages: [] as Array<Record<string, unknown>>, character:{character:null as string | null,greeting:""}, sound: null as Blob | null, user: {super_admin:true, tv_only:false, email:"admin"} }));
vi.mock("../src/api/client", () => ({
  get: vi.fn(async (path: string) => path.endsWith("/character") ? state.character : path.includes("corridor-tv") ? state.pages : { projects: [], fy:"2026-27", months:[], reportMonth:null, portfolio:[], groups:[] }),
  api: { get: vi.fn(async () => ({status:state.sound ? 200 : 204, data:state.sound})),
    put: vi.fn(async (path: string, body: {pages: Array<Record<string, unknown>>} | File) => { if (path.endsWith('/audio')) state.sound = body as File; else if (path.endsWith('/character')) state.character = body as unknown as typeof state.character; else state.pages = (body as {pages: Array<Record<string, unknown>>}).pages; return {data:{data:state.pages}}; }),
    delete: vi.fn(async () => {state.sound = null;}) },
  errorMessage: (error: unknown) => String(error),
}));
vi.mock("../src/modules/monitoring/TvRedesign", () => ({ TvRedesign: () => null }));
vi.mock("../src/context/AuthContext", () => ({useAuth: () => ({user:state.user, can: () => false})}));
import { CorridorTv } from "../src/modules/monitoring/CorridorTv";
import { api } from "../src/api/client";

afterEach(() => { cleanup(); state.pages = []; state.sound = null; state.character = {character:null,greeting:""}; state.user = {super_admin:true, tv_only:false, email:"admin"}; localStorage.removeItem("corridor-tv-slide-order"); vi.clearAllMocks(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("saves a character and displays the selected greeting beside the live slide", async () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  const view = render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  expect(await screen.findByRole("button", {name:"Sutradhar woman engineer"})).toBeTruthy();
  expect(screen.getByRole("button", {name:"Sutradhar lion cub"})).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", {name:"Sutradhar engineer"}));
  fireEvent.change(screen.getByLabelText("Greeting banner"), {target:{value:"Happy Diwali!"}});
  fireEvent.click(screen.getByRole("button", {name:"Save display character"}));
  await screen.findByText("Display character saved.");
  expect(state.character).toEqual({character:"engineer",greeting:"Happy Diwali!"});
  view.unmount();
  state.pages = [{title:"Notice",text:"Message",inSlideshow:true}];
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><CorridorTv /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Start TV display"}));
  const banner = await screen.findByLabelText("Festival greeting");
  expect(banner.textContent).toContain("Happy Diwali!");
  expect(within(banner).getByAltText("Sutradhar engineer")).toBeTruthy();
});

it("saves a display sound and loops it during the live display", async () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  URL.createObjectURL = vi.fn(() => "blob:display-sound");
  URL.revokeObjectURL = vi.fn();
  const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  const view = render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  const upload = (await screen.findByText("Choose sound")).querySelector('input') as HTMLInputElement;
  const file = new File([new Uint8Array(21 * 1024 * 1024)], "sound.wav", {type:"audio/wav"});
  fireEvent.change(upload, {target:{files:[file]}});
  fireEvent.click(screen.getByRole("button", {name:"Save sound"}));
  await screen.findByText("Display sound saved.");
  expect(state.sound).toBe(file);
  view.unmount();
  state.pages = [{title:"Notice",text:"Message",inSlideshow:true}];
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><CorridorTv /></QueryClientProvider>);
  await screen.findByRole("checkbox", {name:"Notice"});
  await waitFor(() => expect(document.querySelector('audio')?.src).toBe("blob:display-sound"));
  const audio = document.querySelector('audio')!;
  expect(audio.loop).toBe(true);
  fireEvent.click(screen.getByRole("button", {name:"Start TV display"}));
  await waitFor(() => expect(play).toHaveBeenCalled());
  fireEvent.click(screen.getByRole("button", {name:"Exit display"}));
  expect(audio.pause).toHaveBeenCalled();
});

it("manages card inclusion without deleting the saved card", async () => {
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Add announcement"}));
  fireEvent.click(screen.getByRole("button", {name:"Save cards and sequence"}));
  await waitFor(() => expect(state.pages[0]?.inSlideshow).toBe(true));
  await waitFor(() => expect((screen.getByRole("button", {name:"Save cards and sequence"}) as HTMLButtonElement).disabled).toBe(true));
  fireEvent.click(screen.getByRole("button", {name:"Remove from ready"}));
  fireEvent.click(screen.getByRole("button", {name:"Save cards and sequence"}));
  await waitFor(() => expect(state.pages[0]?.inSlideshow).toBe(false));
  expect(state.pages[0]?.title).toBe("Announcement");
  expect(api.put).toHaveBeenCalledTimes(2);
});

it("filters saved cards and changes readiness from the management sequence", async () => {
  state.pages = [{title:"Safety update",text:"Safety",inSlideshow:true}, {title:"Annual note",text:"Message",inSlideshow:true}];
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  const library = await screen.findByRole("region", {name:"Card library"});
  fireEvent.change(within(library).getByLabelText("Search cards by title"), {target:{value:"Annual"}});
  expect(within(library).queryByRole("button", {name:"Preview Safety update"})).toBeNull();
  fireEvent.click(within(library).getByRole("button", {name:"Preview Annual note"}));
  expect(within(screen.getByRole("region", {name:"Selected display preview"})).getByText("Annual note")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", {name:"Remove from ready: Annual note"}));
  fireEvent.click(screen.getByRole("button", {name:"Save changes"}));
  await waitFor(() => expect(state.pages[1]?.inSlideshow).toBe(false));
});

it("adds selected holidays as editable ready cards and exposes them on Live Display", async () => {
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  const view = render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  expect(await screen.findByRole("button", {name:"Add New Year card"})).toBeTruthy();
  fireEvent.click(screen.getByRole("button", {name:"Add festival and holiday cards"}));
  const dialog = screen.getByRole("dialog", {name:"Select holiday cards"});
  fireEvent.click(within(dialog).getByRole("checkbox", {name:/New Year/}));
  fireEvent.click(within(dialog).getByRole("checkbox", {name:/Republic Day/}));
  fireEvent.click(within(dialog).getByRole("checkbox", {name:/Diwali/}));
  fireEvent.click(within(dialog).getByRole("button", {name:"Add selected cards"}));
  fireEvent.click(await screen.findByRole("button", {name:"Save cards and sequence"}, {timeout:5000}));
  await waitFor(() => expect(state.pages).toEqual(expect.arrayContaining([
    expect.objectContaining({holiday:"new-year", inSlideshow:true}),
    expect.objectContaining({holiday:"republic-day", inSlideshow:true}),
    expect.objectContaining({holiday:"diwali", inSlideshow:true}),
  ])));
  view.unmount();
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><CorridorTv /></QueryClientProvider>);
  expect((await screen.findByRole("checkbox", {name:"New Year"}) as HTMLInputElement).checked).toBe(true);
  expect((screen.getByRole("checkbox", {name:"Republic Day"}) as HTMLInputElement).checked).toBe(true);
  expect((screen.getByRole("checkbox", {name:"Diwali"}) as HTMLInputElement).checked).toBe(true);
});

it("previews and saves the steelworks New Year template with a custom message", async () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  state.pages = [{title:"New Year",text:"Happy New Year",holiday:"new-year",inSlideshow:true}];
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Steelworks New Year 2027 template"}));
  fireEvent.change(screen.getByLabelText("Greeting message"), {target:{value:"A bright and safe year ahead!"}});
  expect(within(screen.getByLabelText("Steelworks New Year card")).getByText("A bright and safe year ahead!")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", {name:"Save cards and sequence"}));
  await waitFor(() => expect(state.pages[0]).toMatchObject({holiday:"new-year",template:1,text:"A bright and safe year ahead!"}));
});

it("previews and saves the Projects Mines CMLO New Year template", async () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  state.pages = [{title:"New Year",text:"Happy New Year",holiday:"new-year",inSlideshow:true}];
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Projects Mines CMLO New Year 2027 template"}));
  fireEvent.change(screen.getByLabelText("Greeting message"), {target:{value:"A safe and successful year!"}});
  const preview = screen.getByLabelText("Projects Mines CMLO New Year card");
  expect(within(preview).getByText("A safe and successful year!")).toBeTruthy();
  expect(within(preview).getByAltText(/Raurkela Steel Plant/).getAttribute("src")).toBe("/branding/new-year-projects-mines-cmlo.jpg");
  fireEvent.click(screen.getByRole("button", {name:"Save cards and sequence"}));
  await waitFor(() => expect(state.pages[0]).toMatchObject({holiday:"new-year",template:2,text:"A safe and successful year!"}));
});

it("keeps Live Display limited to selecting items and starting playback", async () => {
  state.pages = [{title:"Safety", text:"Safety message", inSlideshow:true}, {title:"Birthday", text:"Best wishes", inSlideshow:false}];
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv /></QueryClientProvider>);
  const safety = await screen.findByRole("checkbox", {name:"Safety"}) as HTMLInputElement;
  expect(safety.checked).toBe(true);
  expect(screen.queryByRole("checkbox", {name:"Birthday"})).toBeNull();
  expect(screen.getByRole("button", {name:"Start TV display"})).toBeTruthy();
  expect(screen.queryByRole("button", {name:"Add announcement"})).toBeNull();
  expect(screen.queryByText("Slideshow sequence")).toBeNull();
  fireEvent.click(safety);
  expect((screen.getByRole("button", {name:"Start TV display"}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(safety);
  expect((screen.getByRole("button", {name:"Start TV display"}) as HTMLButtonElement).disabled).toBe(false);
  expect(api.put).not.toHaveBeenCalled();
  expect(state.pages[0].inSlideshow).toBe(true);
});

it("shows a saved card in Live Display when management marks it ready", async () => {
  state.pages = [{title:"Birthday", text:"Best wishes", inSlideshow:false}];
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  const view = render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Mark ready for display"}));
  fireEvent.click(screen.getByRole("button", {name:"Save cards and sequence"}));
  await waitFor(() => expect(state.pages[0]?.inSlideshow).toBe(true));
  view.unmount();
  const liveClient = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={liveClient}><CorridorTv /></QueryClientProvider>);
  expect((await screen.findByRole("checkbox", {name:"Birthday"}) as HTMLInputElement).checked).toBe(true);
});

it("saves the administrator's display sequence in the browser", async () => {
  state.pages = [{title:"Safety",text:"Safety message",inSlideshow:true},{title:"Birthday",text:"Best wishes",inSlideshow:true}];
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  const view = render(<QueryClientProvider client={client}><CorridorTv /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Move Birthday up"}));
  const list = screen.getByRole("region", {name:"Display sequence"}).querySelectorAll("li");
  expect(list[0].textContent).toContain("Birthday");
  view.unmount();
  render(<QueryClientProvider client={client}><CorridorTv /></QueryClientProvider>);
  await screen.findByRole("button", {name:"Move Birthday down"});
  expect(screen.getByRole("region", {name:"Display sequence"}).querySelectorAll("li")[0].textContent).toContain("Birthday");
});

it("allows the Digital account to arrange the display without editing cards", async () => {
  state.user = {super_admin:false, tv_only:true, email:"digital"};
  state.pages = [{title:"Safety",text:"Safety message",inSlideshow:true},{title:"Birthday",text:"Best wishes",inSlideshow:true}];
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Move Birthday up"}));
  expect(screen.getByRole("region", {name:"Display sequence"}).querySelectorAll("li")[0].textContent).toContain("Birthday");
  expect(screen.queryByRole("button", {name:"Add announcement"})).toBeNull();
  expect(api.put).not.toHaveBeenCalled();
});

it("provides card management on the separate Display Management page", async () => {
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  expect(await screen.findByText("Display Management")).toBeTruthy();
  expect(screen.getByRole("button", {name:"Add announcement"})).toBeTruthy();
  expect(screen.queryByRole("button", {name:"Start TV display"})).toBeNull();
  fireEvent.click(screen.getByRole("button", {name:"Add announcement"}));
  fireEvent.click(screen.getByRole("button", {name:"Save cards and sequence"}));
  await waitFor(() => expect(state.pages[0]?.title).toBe("Announcement"));
});

it("previews and saves an adjusted retirement portrait", async () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  state.pages = [{title:"Retirement", text:"Best wishes", retirement:true, template:1, portrait:"data:image/jpeg;base64,YQ==", inSlideshow:true}];
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Person's name"), {target:{value:"Ravi Kumar"}});
  fireEvent.change(screen.getByLabelText("Designation"), {target:{value:"General Manager"}});
  const horizontal = await screen.findByLabelText("Horizontal position");
  fireEvent.change(horizontal, {target:{value:"70"}});
  fireEvent.change(screen.getByLabelText("Zoom"), {target:{value:"1.5"}});
  expect((screen.getByAltText("Honoree portrait") as HTMLImageElement).style.objectPosition).toBe("70% 50%");
  expect(screen.getByText("Superannuation")).toBeTruthy();
  expect(within(screen.getByLabelText("Card preview")).getByText("Ravi Kumar")).toBeTruthy();
  expect(within(screen.getByLabelText("Card preview")).getByText("General Manager")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", {name:"Save cards and sequence"}));
  await waitFor(() => expect(state.pages[0]).toMatchObject({title:"Ravi Kumar", designation:"General Manager", portraitX:70, portraitZoom:1.5}));
  vi.unstubAllGlobals();
});

it("offers the projects retirement template for an existing card", async () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  state.pages = [{title:"Santosh", designation:"Engineer", text:"Best wishes", retirement:true, portrait:"data:image/jpeg;base64,YQ==", inSlideshow:true}];
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Projects retirement template"}));
  const preview = within(screen.getByLabelText("Card preview"));
  expect(preview.getByText("Heartfelt Congratulations")).toBeTruthy();
  expect(preview.getByText("Santosh")).toBeTruthy();
  expect(preview.getByText("Engineer")).toBeTruthy();
  expect(preview.getByText("Best wishes")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", {name:"Save cards and sequence"}));
  await waitFor(() => expect(state.pages[0]).toMatchObject({template:2, designation:"Engineer"}));
  vi.unstubAllGlobals();
});

it("fills the reference appreciation message for a new projects retirement card", async () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Add retirement card"}));
  fireEvent.click(screen.getByRole("button", {name:"Projects retirement template"}));
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toContain("A sincere appreciation for your valuable contribution");
  expect((screen.getByLabelText("Message") as HTMLTextAreaElement).value).toContain("work behind the scenes");
  vi.unstubAllGlobals();
});

it("saves an editable inauguration card ready for display", async () => {
  const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><CorridorTv management /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", {name:"Add inauguration card"}));
  fireEvent.change(screen.getByLabelText("Page 1 title"), {target:{value:"TS-2 Project"}});
  fireEvent.change(screen.getByLabelText("Event date"), {target:{value:"2026-12-18"}});
  fireEvent.change(screen.getByLabelText("Event time"), {target:{value:"11:00"}});
  fireEvent.change(screen.getByLabelText("Inauguration by"), {target:{value:"Honourable DIC"}});
  fireEvent.click(screen.getByRole("button", {name:"Save cards and sequence"}));
  await waitFor(() => expect(state.pages[0]).toMatchObject({title:"TS-2 Project", inauguration:true, eventDate:"2026-12-18", eventTime:"11:00", inauguratedBy:"Honourable DIC", inSlideshow:true}));
});
