import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

function resolveDemoPassword(): string {
  if (process.env.E2E_DEMO_PASSWORD) {
    return process.env.E2E_DEMO_PASSWORD;
  }
  if (process.env.SEED_DEMO_PASSWORD) {
    return process.env.SEED_DEMO_PASSWORD;
  }
  const envPath = path.resolve(process.cwd(), "..", ".env");
  if (fs.existsSync(envPath)) {
    const lines = fs.readFileSync(envPath, "utf8").split(/\r?\n/);
    for (const line of lines) {
      const match = line.match(/^SEED_DEMO_PASSWORD=(.+)$/);
      if (match) {
        return match[1].trim();
      }
    }
  }
  throw new Error(
    "Set E2E_DEMO_PASSWORD or configure SEED_DEMO_PASSWORD in ../.env before running E2E tests."
  );
}

const DEMO_PASSWORD = resolveDemoPassword();

async function loginAs(page: Page, email: string): Promise<void> {
  await page.goto("/login");
  await expect(
    page.getByRole("heading", { name: /Sign in to SupportDesk CRM/i })
  ).toBeVisible();
  await page.getByLabel(/Work Email/i).fill(email);
  await page.getByLabel(/^Password$/i).fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: /Sign In/i }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

async function logout(page: Page): Promise<void> {
  await page.getByRole("button", { name: /Sign Out/i }).click();
  await expect(page).toHaveURL(/\/login$/);
}

test.describe("SupportDesk CRM End-to-End Journeys", () => {
  test("executes complete customer, agent + AI, team lead, admin, and mobile journeys", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];

    page.on("console", (msg) => {
      if (msg.type() === "error") {
        // Ignore expected 403/401 logs triggered intentionally when verifying RBAC guards
        const text = msg.text();
        if (!text.includes("401") && !text.includes("403")) {
          consoleErrors.push(text);
        }
      }
    });
    page.on("pageerror", (err) => {
      pageErrors.push(err.message);
    });

    const uniqueSuffix = Date.now();
    const e2eTitle = `E2E Invoice webhook outage ${uniqueSuffix}`;
    const internalSecret = `INTERNAL_E2E_ONLY_${uniqueSuffix}`;

    // 1. Customer login, analytics scoping, protected route denial, and AI ticket creation
    await loginAs(page, "alice.mercer@acme.example.com");
    await expect(
      page.getByRole("heading", { name: /Customer Support Portal/i })
    ).toBeVisible();
    await expect(page.getByText(/SLA Compliance/i)).toBeVisible();
    await expect(page.getByText(/Team Workload/i)).toHaveCount(0);

    // Role-based route guard verification
    await page.goto("/admin/users");
    await expect(page.getByText("Access Restricted")).toBeVisible();

    // Create ticket using AI triage prediction
    await page.goto("/tickets/new");
    await page.getByLabel(/Subject \/ Title/i).fill(e2eTitle);
    await page
      .getByLabel(/Description/i)
      .fill("Production outage blocking invoice exports with HTTP 500!");
    await page
      .getByRole("button", { name: /Predict Category & Priority/i })
      .click();
    await expect(page.getByText(/Suggested Category:/i)).toBeVisible();
    await page.getByRole("button", { name: /Apply Suggestions/i }).click();
    await page.getByRole("button", { name: /Submit Ticket/i }).click();

    await expect(page).toHaveURL(/\/tickets\/[0-9a-f-]+$/);
    const createdTicketUrl = page.url();
    await expect(page.getByRole("heading", { name: e2eTitle })).toBeVisible();

    // Customer adds public reply and does NOT see internal note or staff controls
    await expect(page.getByText(/Staff Workflow Controls/i)).toHaveCount(0);
    await expect(page.getByText(/Internal Note \(Staff Only\)/i)).toHaveCount(0);
    await page
      .getByLabel(/Write a public reply/i)
      .fill("Customer reply: please check urgently.");
    await page.getByRole("button", { name: /Send Reply/i }).click();
    await expect(
      page.getByText("Customer reply: please check urgently.")
    ).toBeVisible();

    // Customer views ticket listing
    await page.goto("/tickets");
    await expect(page.getByText(e2eTitle)).toBeVisible();

    await logout(page);

    // 2. Agent login, internal note, AI analysis + editable draft, and workflow update
    await loginAs(page, "agent1@supportdesk.local");
    await expect(
      page.getByRole("heading", { name: /Agent Support Console/i })
    ).toBeVisible();

    await page.goto(createdTicketUrl);
    await expect(page.getByRole("heading", { name: e2eTitle })).toBeVisible();

    // Add internal note
    await page
      .getByRole("button", { name: /Internal Note \(Staff Only\)/i })
      .click();
    await page.getByLabel(/Write an internal note/i).fill(internalSecret);
    await page.getByRole("button", { name: /Add Internal Note/i }).click();
    await expect(page.getByText(internalSecret)).toBeVisible();

    // Run AI Support Assistant & edit suggested reply without auto-sending
    await page.getByRole("button", { name: /Analyze Ticket/i }).click();
    await expect(page.getByText(/Sentiment:/i)).toBeVisible();
    const draftTextarea = page.getByLabel(/Editable Suggested Reply/i);
    await expect(draftTextarea).not.toHaveValue("");
    const editedDraft = `Edited AI response (${uniqueSuffix}): engineering is actively investigating.`;
    await draftTextarea.fill(editedDraft);
    await page
      .getByRole("button", { name: /Use Draft in Public Reply/i })
      .click();
    await expect(page.getByLabel(/Write a public reply/i)).toHaveValue(
      editedDraft
    );

    // Update ticket status cleanly
    await page.getByLabel(/^Status$/i).selectOption("in_progress");
    await page.getByRole("button", { name: /Save Workflow Changes/i }).click();
    await expect(page.getByText(/Ticket updated/i)).toBeVisible();

    await logout(page);

    // 3. Re-verify Customer NEVER sees internal note added by Agent
    await loginAs(page, "alice.mercer@acme.example.com");
    await page.goto(createdTicketUrl);
    await expect(page.getByRole("heading", { name: e2eTitle })).toBeVisible();
    await expect(page.getByText(internalSecret)).toHaveCount(0);
    await logout(page);

    // 4. Team Lead analytics workload & SLA breach visibility
    await loginAs(page, "lead@supportdesk.local");
    await expect(
      page.getByRole("heading", { name: /Team Lead Operations Dashboard/i })
    ).toBeVisible();
    await expect(page.getByText(/Team Workload/i)).toBeVisible();

    await page.getByRole("link", { name: "SLA Breaches", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: /SLA Breach Report/i })
    ).toBeVisible();
    await logout(page);

    // 5. Admin navigation + mobile responsive layout check (375x812)
    await loginAs(page, "admin@supportdesk.local");
    await expect(
      page.getByRole("heading", { name: /System Administration Overview/i })
    ).toBeVisible();

    await page.getByRole("link", { name: "Users", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: /User Management/i })
    ).toBeVisible();

    await page.getByRole("link", { name: "SLA Policies", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: /SLA Policy Configuration/i })
    ).toBeVisible();

    await page
      .getByRole("link", { name: "Companies & Contacts", exact: true })
      .click();
    await expect(
      page.getByRole("heading", { name: /Companies & Contacts/i })
    ).toBeVisible();

    // Mobile layout verification
    await page.setViewportSize({ width: 375, height: 812 });
    const menuToggle = page.getByRole("button", {
      name: /Open navigation menu/i,
    });
    await expect(menuToggle).toBeVisible();
    await menuToggle.click();
    await page.getByRole("link", { name: "Tickets", exact: true }).click();
    await expect(page).toHaveURL(/\/tickets$/);

    const hasHorizontalOverflow = await page.evaluate(
      () =>
        document.documentElement.scrollWidth >
        document.documentElement.clientWidth
    );
    expect(hasHorizontalOverflow).toBe(false);

    expect(pageErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });
});
