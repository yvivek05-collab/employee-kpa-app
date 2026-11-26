import { test, expect } from "@playwright/test";
test("foundation: authenticate, create employee, inspect history and create cycle", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/login");
  await page
    .getByLabel("Username, email or employee number")
    .fill(process.env.E2E_EMAIL!);
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.E2E_PASSWORD!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Admin Dashboard" }),
  ).toBeVisible();
  await page.screenshot({ path: "test-results/overview.png", fullPage: true });
  await page
    .getByRole("button", { name: "People & Organization", exact: true })
    .click();
  await page.getByRole("link", { name: "Employees", exact: true }).click();
  await page.getByRole("button", { name: "Add employee" }).click();
  await expect(
    page.getByRole("textbox", {
      name: "Reporting Officer SAIL ID",
      exact: true,
    }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("textbox", {
      name: "Reviewing Officer SAIL ID",
      exact: true,
    }),
  ).toHaveCount(0);
  await page.screenshot({
    path: "test-results/employee-details-only.png",
    fullPage: true,
  });
  const employeeDialog = page.getByRole("dialog");
  await expect(employeeDialog.getByRole("textbox")).toHaveCount(4);
  await expect(employeeDialog.getByRole("combobox")).toHaveCount(2);
  await expect(
    employeeDialog.getByRole("combobox", { name: "DEPARTMENT", exact: true }),
  ).toBeVisible();
  await expect(
    employeeDialog.getByRole("combobox", { name: "DESIGNATION", exact: true }),
  ).toBeVisible();
  await expect(
    employeeDialog.getByRole("textbox", { name: "Email ID", exact: true }),
  ).toHaveCount(0);
  const id = "E2E" + Date.now();
  await page
    .getByRole("textbox", { name: "NAME", exact: true })
    .fill("Test Employee");
  await page.getByRole("textbox", { name: "SAIL PL NO", exact: true }).fill(id);
  await page
    .getByRole("textbox", { name: "RSP PL NO", exact: true })
    .fill("P" + id);

  await page.getByRole("button", { name: "Save record" }).click();
  await expect(page.getByText("Record saved successfully")).toBeVisible();
  await page.getByPlaceholder("Search records…").fill(id);
  await expect(page.getByRole("cell", { name: id, exact: true })).toBeVisible();
  await page.getByRole("button", { name: "View / edit" }).click();
  await expect(
    page.getByRole("textbox", {
      name: "Reviewing Officer SAIL ID",
      exact: true,
    }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("textbox", { name: "SAIL PL NO", exact: true }),
  ).toHaveValue(id);
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await page.getByRole("button", { name: "KPA Setup", exact: true }).click();
  await page
    .getByRole("link", { name: "Appraisal Cycles", exact: true })
    .click();
  await page.getByRole("button", { name: "Add cycle" }).click();
  await page
    .getByRole("textbox", { name: "Cycle name", exact: true })
    .fill("Review cycle " + id);
  await page
    .getByRole("textbox", { name: "Start date", exact: true })
    .fill("2026-01-01");
  await page
    .getByRole("textbox", { name: "End date", exact: true })
    .fill("2026-12-31");
  await page.getByRole("button", { name: "Save record" }).click();
  await expect(page.getByText("Record saved successfully")).toBeVisible();
  await page.getByPlaceholder("Search records…").fill(id);
  await page.getByRole("button", { name: "View / edit" }).click();
  await expect(
    page.getByRole("heading", { name: "Submission periods" }),
  ).toBeVisible();
  await expect(
    page.getByText("2026-01-01", { exact: true }).last(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await page.setViewportSize({ width: 820, height: 1180 });
  await page.screenshot({
    path: "test-results/tablet-cycles.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back" }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});
