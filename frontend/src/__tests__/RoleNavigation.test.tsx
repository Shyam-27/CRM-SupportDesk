import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { AppShell } from "../layouts/AppShell";
import * as api from "../services/api";
import type { UserProfile, UserRole } from "../types/auth";

function makeUser(role: UserRole): UserProfile {
  return {
    id: `user-${role}`,
    email: `${role}@supportdesk.local`,
    full_name: `Test ${role}`,
    role,
    company_id: role === "customer" ? "comp-1" : null,
    contact_id: null,
    is_active: true,
    is_available: true,
    created_at: "2026-12-12T00:00:00Z",
  };
}

async function renderShellForRole(role: UserRole) {
  render(
    <AuthProvider initialUser={makeUser(role)} skipInitialRefresh>
      <MemoryRouter initialEntries={["/dashboard"]}>
        <AppShell>
          <div>Main Content</div>
        </AppShell>
      </MemoryRouter>
    </AuthProvider>
  );
  await waitFor(() => {
    expect(
      screen.getByRole("button", { name: /Notifications \(0 unread\)/i })
    ).toBeInTheDocument();
  });
}

describe("Role-specific AppShell Navigation", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api.apiClient, "get").mockResolvedValue({
      data: {
        items: [],
        total: 0,
        unread_count: 0,
      },
    });
  });

  it("shows customer-only navigation without staff or admin items", async () => {
    await renderShellForRole("customer");

    expect(screen.getByRole("link", { name: "Dashboard" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Tickets" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Raise Ticket" })).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Companies & Contacts" })
    ).toBeInTheDocument();

    expect(screen.queryByRole("link", { name: "SLA Breaches" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Users" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "SLA Policies" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Available for Assignment/i)).not.toBeInTheDocument();
  });

  it("shows agent console navigation with availability toggle but no team lead/admin pages", async () => {
    await renderShellForRole("agent");

    expect(
      screen.getByRole("link", { name: "Companies & Contacts" })
    ).toBeInTheDocument();
    expect(screen.getByText(/Available for Assignment/i)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "SLA Breaches" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Users" })).not.toBeInTheDocument();
  });

  it("shows SLA Breaches for team_lead without admin configuration routes", async () => {
    await renderShellForRole("team_lead");

    expect(screen.getByRole("link", { name: "SLA Breaches" })).toBeInTheDocument();
    expect(screen.getByText(/Available for Assignment/i)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Users" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "SLA Policies" })).not.toBeInTheDocument();
  });

  it("shows full administration navigation for admin", async () => {
    await renderShellForRole("admin");

    expect(screen.getByRole("link", { name: "SLA Breaches" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Users" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "SLA Policies" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "System Health" })).toBeInTheDocument();
  });
});
