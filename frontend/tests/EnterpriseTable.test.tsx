import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { EnterpriseTable } from "../src/components/EnterpriseTable";
afterEach(cleanup);

const rows = Array.from({ length: 25 }, (_, i) => ({ id: String(i), name: `Row ${i + 1}` }));
function setup() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(
    <QueryClientProvider client={client}>
      <EnterpriseTable columns={[{ key: "name", label: "Name" }]} rows={rows} />
    </QueryClientProvider>,
  );
  return invalidate;
}

test("pages rows itself when no paging handlers are given", () => {
  setup();
  expect(screen.getByText("Row 1")).toBeInTheDocument();
  expect(screen.queryByText("Row 21")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /next page/i }));
  expect(screen.getByText("Row 21")).toBeInTheDocument();
  expect(screen.queryByText("Row 1")).not.toBeInTheDocument();
});

test("refresh reloads data instead of only clearing the search", () => {
  const invalidate = setup();
  fireEvent.click(screen.getByRole("button", { name: "Refresh records" }));
  expect(invalidate).toHaveBeenCalled();
});
