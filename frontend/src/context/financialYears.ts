export function currentFinancialYearStart(now = new Date()) {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "numeric",
  }).formatToParts(now);
  const year = Number(parts.find((part) => part.type === "year")!.value);
  const month = Number(parts.find((part) => part.type === "month")!.value);
  return month < 4 ? year - 1 : year;
}

export function reportingMonthLabel(startDate: string) {
  const date = new Date(startDate + "T00:00:00");
  return `${date.toLocaleDateString("en-IN", { month: "long" })}-${String(date.getFullYear()).slice(-2)}`;
}

export function recentFinancialYears<
  T extends { start_date: string; end_date?: unknown; name: string },
>(cycles: T[], now = new Date()): T[] {
  const current = currentFinancialYearStart(now);
  return Array.from({ length: 3 }, (_, offset) => current - offset).flatMap(
    (year) => {
      const cycle = cycles.find(
        (c) =>
          c.start_date === `${year}-04-01` &&
          c.end_date === `${year + 1}-03-31`,
      );
      return cycle
        ? [{ ...cycle, name: `${year}-${String(year + 1).slice(-2)}` }]
        : [];
    },
  );
}
