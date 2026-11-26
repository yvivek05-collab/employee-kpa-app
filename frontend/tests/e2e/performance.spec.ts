import { test, expect } from "@playwright/test";

test("role automation, monthly target and employee achievement with evidence", async ({
  page,
}) => {
  test.setTimeout(90000);
  const id = "FLOW" + Date.now(),
    password = "TestPassword!123";
  const origin = "http://127.0.0.1:5173";
  const login = await page.request.post("/api/v1/auth/login", {
    headers: { Origin: origin },
    data: {
      identifier: process.env.E2E_EMAIL,
      password: process.env.E2E_PASSWORD,
    },
  });
  expect(login.ok()).toBeTruthy();
  const token = (await login.json()).data.access_token;
  const headers = { Authorization: `Bearer ${token}`, Origin: origin };
  const create = async (path: string, data: unknown) => {
    const r = await page.request.post("/api/v1" + path, { headers, data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return (await r.json()).data;
  };
  const read = async (path: string) => {
    const r = await page.request.get("/api/v1" + path, { headers });
    expect(r.ok(), await r.text()).toBeTruthy();
    return (await r.json()).data;
  };
  const now = new Date();
  const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  const start = month + "-01";
  const end =
    month + "-" + new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
  const employee = await create("/employees", {
    employee_number: id,
    full_name: "E2E Performance Employee",
    email: id.toLowerCase() + "@example.org",
    effective_from: start,
    reason: "Browser workflow test",
  });
  const unit = (await read("/performance/units")).items.find(
    (r: { code: string }) => r.code === "NOS",
  );
  await page.goto("/performance/directory");
  await expect(
    page.getByRole("heading", { name: "KPA Directory", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Add record", exact: true }).click();
  await page.getByRole("textbox", { name: "KPA code", exact: true }).fill(id);
  await page
    .getByRole("textbox", { name: "KPA name", exact: true })
    .fill("E2E output " + id);
  await page
    .getByRole("combobox", { name: "Unit of measurement" })
    .fill("Nos.");
  await page.getByRole("option", { name: "Nos.", exact: true }).click();
  await page.getByRole("button", { name: "Save record", exact: true }).click();
  await expect(page.getByText("Record saved successfully")).toBeVisible();
  const kpa = (await read("/performance/directory?search=" + id)).items[0];
  expect(kpa.unit_id).toBe(unit.id);
  const role = await create("/performance/roles", {
    code: id,
    name: "E2E role " + id,
  });
  await create("/performance/mappings", { role_id: role.id, kpa_id: kpa.id });
  await create("/performance/role-assignments", {
    employee_id: employee.id,
    role_id: role.id,
    effective_from: start,
    reason: "Workflow test role",
  });
  const plan = (await read("/performance/plans?search=" + id)).items[0];
  expect(plan.kpa_name).toBe("E2E output " + id);
  const cycle = await create("/appraisal-cycles", {
    name: "E2E performance " + id,
    start_date: start,
    end_date: end,
  });
  const cycleData = (await read("/performance/cycles")).find(
    (c: { id: string }) => c.id === cycle.id,
  );
  const period = cycleData.periods[0];
  const target = await create("/performance/targets", {
    plan_id: plan.id,
    period_id: period.id,
    value: "20",
    reason: "Browser test target",
  });
  const opened = await page.request.put(
    "/api/v1/appraisal-cycles/" + cycle.id,
    {
      headers,
      data: {
        name: cycle.name,
        start_date: start,
        end_date: end,
        status: "Open",
        version: cycle.version,
      },
    },
  );
  expect(opened.ok(), await opened.text()).toBeTruthy();
  const employeeRole = (await read("/roles")).find(
    (r: { name: string }) => r.name === "Employee",
  );
  await create("/accounts", {
    employee_id: employee.id,
    password,
    role_id: employeeRole.id,
    scope: "self",
  });
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByLabel("Username, email or employee number").fill(id);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Employee Dashboard", exact: true }),
  ).toBeVisible();
  const menu = page.getByRole("navigation", { name: "Main navigation" });
  await menu.getByRole("button", { name: "My KPA", exact: true }).click();
  await menu.getByRole("link", { name: "Monthly Update", exact: true }).click();
  await expect(
    page.getByRole("cell", { name: "E2E output " + id, exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "View / edit", exact: true }).click();
  await page
    .getByRole("textbox", { name: "Actual achievement", exact: true })
    .fill("18");
  await page
    .getByRole("textbox", { name: "Change reason", exact: true })
    .fill("Completed monthly output");
  await page
    .getByRole("button", { name: "Save monthly record", exact: true })
    .click();
  await expect(
    page.getByText("Monthly record saved", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "View / edit", exact: true }).click();
  await page
    .getByLabel("Evidence title", { exact: true })
    .fill("Production evidence");
  await page
    .getByLabel("Evidence file", { exact: true })
    .setInputFiles({
      name: "production.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("E2E evidence for " + id),
    });
  await page
    .getByRole("button", { name: "Upload evidence", exact: true })
    .click();
  await expect(
    page.getByText("Evidence uploaded", { exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/employee-performance-flow.png",
    fullPage: true,
  });
  const download = page.waitForEvent("download");
  await page
    .getByRole("button", {
      name: "Production evidence · Download",
      exact: true,
    })
    .click();
  expect((await download).suggestedFilename()).toBe("production.txt");
  const verificationLogin = await page.request.post("/api/v1/auth/login", {
    headers: { Origin: origin },
    data: {
      identifier: process.env.E2E_EMAIL,
      password: process.env.E2E_PASSWORD,
    },
  });
  headers.Authorization =
    "Bearer " + (await verificationLogin.json()).data.access_token;
  const monthly = (await read("/performance/monthly?search=" + id)).items.find(
    (r: { id: string }) => r.id === target.id,
  );
  expect(monthly.actual).toBe("18");
  expect(monthly.evidence_count).toBe(1);
});
