import { expect, test } from "vitest";
import {
  currentFinancialYearStart,
  recentFinancialYears,
} from "../src/context/financialYears";
test("financial year rolls over on April 1 in India", () => {
  expect(currentFinancialYearStart(new Date("2026-03-31T18:29:59Z"))).toBe(
    2025,
  );
  expect(currentFinancialYearStart(new Date("2026-03-31T18:30:00Z"))).toBe(
    2026,
  );
  expect(currentFinancialYearStart(new Date("2027-01-15T12:00:00Z"))).toBe(
    2026,
  );
});
test("only current and last two full financial years appear, newest first", () => {
  const cycles = [2023, 2024, 2025, 2026, 2027].map((year) => ({
    id: String(year),
    name: "Existing year",
    start_date: `${year}-04-01`,
    end_date: `${year + 1}-03-31`,
  }));
  cycles.push({
    id: "partial",
    name: "Partial cycle",
    start_date: "2026-04-01",
    end_date: "2026-04-30",
  });
  const result = recentFinancialYears(cycles, new Date("2026-10-15T12:00:00Z"));
  expect(result.map((c) => c.name)).toEqual(["2026-27", "2025-26", "2024-25"]);
  expect(result.map((c) => c.id)).toEqual(["2026", "2025", "2024"]);
  expect(cycles[3].name).toBe("Existing year");
});

test("reporting month labels have only month and two digit year", async () => {
  const { reportingMonthLabel } = await import("../src/context/financialYears");
  expect(reportingMonthLabel("2026-04-01")).toBe("April-26");
  expect(reportingMonthLabel("2026-05-01")).toBe("May-26");
  expect(reportingMonthLabel("2027-03-01")).toBe("March-27");
});
