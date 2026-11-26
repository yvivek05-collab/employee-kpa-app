import { test, expect } from "@playwright/test";
import { navigation } from "../../src/navigation";
test("only the six requested modules and their retained pages open", async ({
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
    page.getByRole("heading", { name: "Dashboard", exact: true }),
  ).toBeVisible();
  const menu = page.getByRole("navigation", { name: "Main navigation" });
  await page.getByRole("combobox", { name: /^Financial year(?: |$)/ }).click();
  await expect(page.getByRole("option")).toHaveText([
    "2026-27",
    "2025-26",
    "2024-25",
  ]);
  await page.keyboard.press("Escape");
  await expect(menu.getByRole("button")).toHaveCount(5);
  for (const group of navigation) {
    for (const item of group.pages) {
      if (group.pages.length > 1) {
        const toggle = menu.getByRole("button", {
          name: group.title,
          exact: true,
        });
        if ((await toggle.getAttribute("aria-expanded")) === "false")
          await toggle.click();
      }
      await menu.getByRole("link", { name: item.label, exact: true }).click();
      await expect(page).toHaveURL(
        new RegExp(item.to === "/" ? "/$" : item.to + "$"),
      );
      if (item.to === "/admin/add-employee") {
        await expect(page.getByRole("dialog")).toBeVisible();
        await page.getByRole("button", { name: "Cancel", exact: true }).click();
      }
      await expect(page.locator("main h1").first()).toBeVisible();
      await expect(
        page.getByText("An unexpected error occurred", { exact: false }),
      ).toHaveCount(0);
    }
  }
  for (const removed of [
    "/workspace/bulk-actuals",
    "/setup/weightage",
    "/setup/target-revisions",
    "/admin/audit",
    "/projects/team",
    "/workspace/my-kpa",
    "/setup/kpa-import",
  ]) {
    await page.goto(removed);
    await expect(page).toHaveURL(/\/$/);
    await expect(
      page.getByRole("heading", { name: "Dashboard", exact: true }),
    ).toBeVisible();
  }
  await expect(page.getByText("Assigned KPAs", { exact: true })).toBeVisible();
  await page.screenshot({
    path: "test-results/clean-six-module-app.png",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});

test("monthly drafts and annual matrix share records, month selection and evidence", async ({
  page,
}) => {
  await page.goto("/login");
  await page
    .getByLabel("Username, email or employee number")
    .fill(process.env.E2E_EMAIL!);
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.E2E_PASSWORD!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Dashboard", exact: true }),
  ).toBeVisible();
  const plan = {
    id: "plan1",
    employee_id: "employee1",
    employee_name: "Test Employee",
    employee_number: "123",
    role_id: "role1",
    role_name: "Project Manager",
    kpa_code: "KPA001",
    kpa_name: "Schedule Monitoring",
    unit_name: "%",
    value_type: "Percentage",
    project_name: "Project One",
  };
  const periods = Array.from({ length: 12 }, (_, i) => {
    const d = new Date(2026, 3 + i, 1);
    return {
      id: "period" + i,
      start_date: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`,
      lock_date: "2027-12-31",
    };
  });
  const records = [
    {
      ...plan,
      id: "apr",
      plan_id: "plan1",
      period_id: "period0",
      month: "2026-04-01",
      target: "90",
      actual: null as string | null,
      version: 1,
      status: "Draft",
      evidence_count: 0,
      valid_evidence_count: 0,
    },
    {
      ...plan,
      id: "may",
      plan_id: "plan1",
      period_id: "period1",
      month: "2026-05-01",
      target: "80",
      actual: "6",
      version: 1,
      status: "Draft",
      evidence_count: 0,
      valid_evidence_count: 0,
    },
  ];
  let uploaded = false;
  await page.route("**/api/v1/performance/cycles", (r) =>
    r.fulfill({
      json: {
        success: true,
        data: [
          {
            id: "cycle1",
            name: "FY 2026–2027",
            start_date: "2026-04-01",
            end_date: "2027-03-31",
            status: "Open",
            periods,
          },
        ],
      },
    }),
  );
  await page.route("**/api/v1/performance/workflow/assigned-plans?*", (r) =>
    r.fulfill({ json: { success: true, data: { items: [plan], total: 1 } } }),
  );
  await page.route("**/api/v1/performance/workflow/monthly?*", (r) =>
    r.fulfill({ json: { success: true, data: { items: records, total: 2 } } }),
  );
  await page.route("**/api/v1/performance/workflow/monthly/save", (r) => {
    const updates = r
      .request()
      .postDataJSON()
      .rows.map((p: any) => {
        const record = records.find((v) => v.period_id === p.period_id)!;
        record.actual = p.value;
        record.version++;
        record.status = "Submitted";
        return record;
      });
    return r.fulfill({ json: { success: true, data: updates } });
  });
  await page.route("**/api/v1/performance/monthly/apr/evidence?*", (r) => {
    uploaded = true;
    records[0].evidence_count = records[0].valid_evidence_count = 1;
    return r.fulfill({
      status: 201,
      json: { success: true, data: { id: "proof1" } },
    });
  });
  await page.route("**/api/v1/performance/workflow/monthly/apr/evidence", (r) =>
    r.fulfill({
      json: {
        success: true,
        data: uploaded
          ? [
              {
                id: "proof1",
                file_name: "proof.pdf",
                media_type: "application/pdf",
                created_at: "2026-04-05T12:00:00Z",
                uploader: "Test Employee",
                review_status: "Pending",
                current: true,
                can_delete: true,
              },
            ]
          : [],
      },
    }),
  );
  await page.route(
    "**/api/v1/performance/workflow/evidence/proof1/preview",
    (r) =>
      r.fulfill({
        contentType: "application/pdf",
        body: Buffer.from("%PDF-1.4\n proof"),
      }),
  );
  await page.goto("/workspace/monthly-update");
  await expect(page.locator("main").getByRole("combobox")).toHaveCount(0);
  await page.getByRole("combobox", { name: /^Reporting month(?: |$)/ }).click();
  await expect(
    page.getByRole("option", { name: "All months", exact: true }),
  ).toHaveCount(0);
  await page.getByRole("option", { name: "April-26", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Save", exact: true }),
  ).toHaveCount(1);
  await expect(
    page.getByRole("button", { name: "Complete", exact: true }),
  ).toHaveCount(0);
  await page
    .getByRole("textbox", { name: "Actual for KPA001", exact: true })
    .fill("92");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page
    .getByRole("dialog")
    .locator("input[type=file]")
    .setInputFiles({
      name: "proof.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4 proof"),
    });
  await expect(
    page.getByText("1 evidence file(s) uploaded", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "Data saved successfully." }),
  ).toBeVisible();
  await expect(
    page
      .locator(".kpa-save-footer")
      .getByRole("button", { name: "Save", exact: true }),
  ).toBeVisible();
  await page.getByRole("combobox", { name: /^Reporting month(?: |$)/ }).click();
  await page.getByRole("option", { name: "May-26", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "Actual for KPA001", exact: true }),
  ).toHaveValue("6");
  await page.getByRole("combobox", { name: /^Reporting month(?: |$)/ }).click();
  await page.getByRole("option", { name: "April-26", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "Actual for KPA001", exact: true }),
  ).toHaveValue("92");
  await page
    .getByRole("textbox", { name: "Actual for KPA001", exact: true })
    .fill("93");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "Data saved successfully." }),
  ).toBeVisible();
  await page.getByRole("button", { name: "View", exact: true }).click();
  await expect(page.locator('iframe[title="proof.pdf"]')).toBeVisible();
  await page
    .getByRole("button", { name: "Close preview", exact: true })
    .click();
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.reload();
  await expect(
    page.getByRole("combobox", { name: /^Reporting month(?: |$)/ }),
  ).toHaveText("April-26");
  await expect(
    page.getByRole("textbox", { name: "Actual for KPA001", exact: true }),
  ).toHaveValue("93");
  await page.goto("/workspace/kpa");
  await expect(
    page.getByRole("heading", {
      name: "Key Performance Area – Annual Performance Matrix",
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    page
      .locator(".annual-kpa-table thead tr")
      .first()
      .locator('th[colspan="3"]'),
  ).toHaveCount(12);
  await expect(
    page.locator(".annual-kpa-table thead tr").nth(1).locator("th"),
  ).toHaveCount(36);
  await expect(page.locator(".annual-kpa-table tbody input")).toHaveCount(0);
  await expect(
    page.locator(".annual-kpa-table tbody").getByText("93", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("combobox", { name: /^Financial year(?: |$)/ }),
  ).toHaveCount(1);
  await expect(
    page.getByRole("combobox", { name: /^Reporting month(?: |$)/ }),
  ).toHaveCount(0);
  await expect(page.locator("main").getByRole("combobox")).toHaveCount(0);
  await expect(
    page.getByRole("button", {
      name: "Attachments for KPA001 April-26",
      exact: true,
    }),
  ).toBeEnabled();
  await expect(
    page.getByRole("button", {
      name: "Attachments for KPA001 May-26",
      exact: true,
    }),
  ).toBeDisabled();
  await expect(
    page.locator(".annual-evidence-actions.has-attachments"),
  ).toHaveCount(1);
  await expect(
    page.locator(".annual-evidence-actions.no-attachments"),
  ).toHaveCount(11);
  await page
    .getByRole("button", {
      name: "View evidence for KPA001 April-26",
      exact: true,
    })
    .click();

  await expect(page.locator('iframe[title="proof.pdf"]')).toBeVisible();
  await page
    .getByRole("button", { name: "Close preview", exact: true })
    .click();
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.screenshot({
    path: "test-results/annual-kpa-matrix.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() =>
      page
        .locator(".sidebar")
        .evaluate((el) => Math.round(el.getBoundingClientRect().right)),
    )
    .toBeLessThanOrEqual(0);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});
