import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { DataTable } from "../src/components/DataTable";
afterEach(cleanup);
const props = {
  columns: [{ key: "name", label: "Name" }],
  loading: false,
  error: "",
  page: 0,
  pageSize: 20,
  search: "",
  setPage: vi.fn(),
  setPageSize: vi.fn(),
  setSearch: vi.fn(),
  refresh: vi.fn(),
  descending: false,
  toggleSort: vi.fn(),
};
test("renders explicit empty state", () => {
  render(
    <DataTable
      {...props}
      data={{ items: [], total: 0, page: 1, page_size: 20 }}
    />,
  );
  expect(screen.getByText("No records found")).toBeInTheDocument();
});
test("search resets pagination and calls server query handler", () => {
  render(<DataTable {...props} />);
  fireEvent.change(screen.getByPlaceholderText("Search records…"), {
    target: { value: "Asha" },
  });
  expect(props.setSearch).toHaveBeenCalledWith("Asha");
  expect(props.setPage).toHaveBeenCalledWith(0);
});
test("record action identifies selected row", () => {
  const onRow = vi.fn();
  render(
    <DataTable
      {...props}
      data={{
        items: [{ id: "1", name: "Asha" }],
        total: 1,
        page: 1,
        page_size: 20,
      }}
      onRow={onRow}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "View / edit" }));
  expect(onRow).toHaveBeenCalledWith({ id: "1", name: "Asha" });
});
test("errors offer retry", () => {
  render(<DataTable {...props} error="Server unavailable" />);
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(props.refresh).toHaveBeenCalled();
});
