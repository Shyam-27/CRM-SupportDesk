import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NotificationBell } from "../components/NotificationBell";
import { AuthProvider } from "../context/AuthContext";
import { TicketDetailPage } from "../pages/TicketDetailPage";
import * as api from "../services/api";
import type { UserProfile } from "../types/auth";
import type { TicketDetail } from "../types/ticket";

const customerUser: UserProfile = {
  id: "cust-1",
  email: "alice.mercer@acme.example.com",
  full_name: "Alice Mercer",
  role: "customer",
  company_id: "comp-1",
  contact_id: "cont-1",
  is_active: true,
  is_available: false,
  created_at: "2026-12-12T00:00:00Z",
};

const agentUser: UserProfile = {
  ...customerUser,
  id: "agent-1",
  email: "agent1@supportdesk.local",
  full_name: "Jordan Lee",
  role: "agent",
  company_id: null,
  contact_id: null,
  is_available: true,
};

const baseTicket: TicketDetail = {
  id: "ticket-1",
  ticket_number: "TKT-1001",
  company_id: "comp-1",
  company_name: "Acme Corp",
  contact_id: "cont-1",
  contact_name: "Alice Mercer",
  created_by_id: "cust-1",
  assigned_to_id: "agent-1",
  assigned_to_name: "Jordan Lee",
  title: "Cannot export monthly billing CSV",
  description: "Clicking export fails with timeout.",
  category: "billing",
  priority: "high",
  status: "open",
  version: 1,
  first_responded_at: null,
  resolved_at: null,
  closed_at: null,
  reopened_count: 0,
  created_at: "2026-12-12T09:00:00Z",
  updated_at: "2026-12-12T09:00:00Z",
  sla_tracking: {
    policy_name: "High Priority SLA",
    snapshot_first_response_minutes: 240,
    snapshot_resolution_minutes: 1440,
    first_response_due_at: "2026-12-12T13:00:00Z",
    first_responded_at: null,
    first_response_breached: false,
    resolution_due_at: "2026-12-13T09:00:00Z",
    resolved_at: null,
    resolution_breached: false,
    is_paused: false,
    paused_at: null,
    total_paused_seconds: 0,
    escalated_at: null,
  },
  comments: [
    {
      id: "c1",
      ticket_id: "ticket-1",
      author_id: "cust-1",
      author_name: "Alice Mercer",
      author_role: "customer",
      body: "Please help with CSV export.",
      is_internal: false,
      created_at: "2026-12-12T09:05:00Z",
    },
  ],
  history: [],
  attachments: [],
};

describe("Customer Ticket Visibility & Staff Internal Notes", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("hides internal-note toggle and staff workflow controls from customers", async () => {
    vi.spyOn(api.apiClient, "get").mockResolvedValue({ data: baseTicket });

    render(
      <AuthProvider initialUser={customerUser} skipInitialRefresh>
        <MemoryRouter initialEntries={["/tickets/ticket-1"]}>
          <Routes>
            <Route path="/tickets/:ticketId" element={<TicketDetailPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(
      await screen.findByText(/Cannot export monthly billing CSV/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/Please help with CSV export./i)).toBeInTheDocument();
    expect(screen.queryByText(/Internal Note/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Staff Workflow Controls/i)).not.toBeInTheDocument();
  });

  it("shows internal note option and distinct internal styling to agents", async () => {
    vi.spyOn(api.apiClient, "get").mockImplementation(async (url) => {
      if (url === "/tickets/ticket-1") {
        return {
          data: {
            ...baseTicket,
            comments: [
              ...baseTicket.comments,
              {
                id: "c2",
                ticket_id: "ticket-1",
                author_id: "agent-1",
                author_name: "Jordan Lee",
                author_role: "agent",
                body: "Checking database worker timeout logs.",
                is_internal: true,
                created_at: "2026-12-12T09:10:00Z",
              },
            ],
          },
        };
      }
      return {
        data: { items: [agentUser], total: 1 },
      };
    });

    render(
      <AuthProvider initialUser={agentUser} skipInitialRefresh>
        <MemoryRouter initialEntries={["/tickets/ticket-1"]}>
          <Routes>
            <Route path="/tickets/:ticketId" element={<TicketDetailPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(
      await screen.findByText(/Checking database worker timeout logs./i)
    ).toBeInTheDocument();
    expect(
      screen.getAllByText(/Internal Note \(Staff Only\)/i).length
    ).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Staff Workflow Controls/i)).toBeInTheDocument();
  });
});

describe("NotificationBell integration", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("displays unread count, opens notifications list, and marks notifications as read", async () => {
    vi.spyOn(api.apiClient, "get").mockResolvedValue({
      data: {
        items: [
          {
            id: "notif-1",
            user_id: "cust-1",
            ticket_id: "ticket-1",
            notification_type: "agent_reply",
            title: "Agent replied to TKT-1001",
            message: "Jordan Lee replied to your ticket.",
            is_read: false,
            created_at: "2026-12-12T10:00:00Z",
          },
        ],
        total: 1,
        unread_count: 1,
      },
    });

    const patchSpy = vi.spyOn(api.apiClient, "patch").mockResolvedValue({
      data: {
        id: "notif-1",
        user_id: "cust-1",
        ticket_id: "ticket-1",
        notification_type: "agent_reply",
        title: "Agent replied to TKT-1001",
        message: "Jordan Lee replied to your ticket.",
        is_read: true,
        created_at: "2026-12-12T10:00:00Z",
      },
    });

    const postSpy = vi.spyOn(api.apiClient, "post").mockResolvedValue({
      data: { marked_count: 1 },
    });

    render(
      <MemoryRouter>
        <NotificationBell />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("1")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Notifications/i }));

    const itemButton = await screen.findByRole("button", {
      name: /Agent replied to TKT-1001/i,
    });
    expect(itemButton).toBeInTheDocument();

    fireEvent.click(itemButton);

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith("/notifications/notif-1/read");
    });

    // Re-open notification panel after clicking the item navigated & closed it
    fireEvent.click(screen.getByRole("button", { name: /Notifications/i }));
    fireEvent.click(await screen.findByRole("button", { name: /Mark all read/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith("/notifications/read-all");
    });
  });
});
