import { test, expect } from "@playwright/test";
test("admin previews and imports an employee list", async ({ page }) => {
  await page.goto("/login");
  await page
    .getByLabel("Username, email or employee number")
    .fill(process.env.E2E_EMAIL!);
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.E2E_PASSWORD!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page
    .getByRole("button", { name: "People & Organization", exact: true })
    .click();
  await page.getByRole("link", { name: "Employees", exact: true }).click();
  await page.getByRole("button", { name: "Upload employee list" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download Excel template" }).click();
  expect((await download).suggestedFilename()).toBe(
    "employee-import-template.xlsx",
  );
  const id = "UP" + Date.now();
  await page.getByLabel("Employee list file").setInputFiles({
    name: "employees.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      `SAIL PL NO,RSP PL NO,NAME,DEPARTMENT,DESIGNATION,MOBILE NO\n${id},P${id},Upload Test Employee,,,0999999999\n`,
    ),
  });
  await page.getByRole("button", { name: "Validate & preview" }).click();
  await expect(
    page.getByText("All 1 rows are valid. Review below and confirm to import."),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/employee-import-preview.png",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Import 1 employees", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Confirm import", exact: true })
    .click();
  await expect(
    page.getByText("1 employees imported successfully."),
  ).toBeVisible();
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await page.getByPlaceholder("Search records…").fill(id);
  await expect(page.getByRole("cell", { name: id, exact: true })).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "Upload Test Employee", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(page.getByRole("cell", { name: id, exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page
    .getByLabel("Reason for deletion")
    .fill("Remove browser test employee");
  await page.screenshot({
    path: "test-results/employee-delete-confirmation.png",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Delete employee", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "No records found" }),
  ).toBeVisible();
});
