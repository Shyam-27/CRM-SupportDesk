import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { CreateTicketPage } from "../pages/CreateTicketPage";
import { DashboardPage } from "../pages/DashboardPage";
import { TicketDetailPage } from "../pages/TicketDetailPage";
import * as api from "../services/api";
import type { AnalyticsDashboardResponse } from "../types/ai";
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

const sampleTicket: TicketDetail = {
  id: "ticket-1",
  ticket_number: "TCK-0001",
  company_id: "comp-1",
  company_name: "Acme Corporation",
  contact_id: "cont-1",
  contact_name: "Alice Mercer",
  created_by_id: "cust-1",
  assigned_to_id: "agent-1",
  assigned_to_name: "Jordan Lee",
  title: "Invoice webhook failing with 500 error",
  description: "Urgent outage blocking payments!",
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
  sla_tracking: null,
  comments: [],
  history: [],
  attachments: [],
};

const sampleAnalytics: AnalyticsDashboardResponse = {
  scope_company_id: null,
  total_tickets: 4,
  open_tickets: 3,
  resolved_tickets: 1,
  closed_tickets: 0,
  avg_resolution_hours: 4.5,
  sla_compliance_percentage: 75.0,
  first_response_breaches: 1,
  resolution_breaches: 0,
  tickets_by_status: [
    { status: "new", count: 1 },
    { status: "open", count: 2 },
    { status: "in_progress", count: 0 },
    { status: "waiting_on_customer", count: 0 },
    { status: "resolved", count: 1 },
    { status: "closed", count: 0 },
  ],
  tickets_by_priority: [
    { priority: "urgent", count: 1, open_count: 1 },
    { priority: "high", count: 2, open_count: 2 },
    { priority: "medium", count: 1, open_count: 0 },
    { priority: "low", count: 0, open_count: 0 },
  ],
  tickets_by_category: [
    { category: "billing", count: 2 },
    { category: "technical", count: 2 },
    { category: "account", count: 0 },
    { category: "bug", count: 0 },
    { category: "feature_request", count: 0 },
    { category: "general", count: 0 },
  ],
  agent_workload: [
    {
      user_id: "agent-1",
      full_name: "Jordan Lee",
      role: "agent",
      is_active: true,
      is_available: true,
      open_tickets: 2,
      resolved_tickets: 1,
      breached_tickets: 1,
    },
  ],
  ticket_trends: [
    { date: "2026-12-12", created_count: 4, resolved_count: 1 },
  ],
  recent_activity: [],
};

describe("Day 6 AI Triage & Reply Suggestion Frontend", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("displays predicted category & priority on CreateTicketPage and lets user apply them", async () => {
    vi.spyOn(api.apiClient, "get").mockResolvedValue({
      data: { items: [{ id: "cont-1", full_name: "Alice Mercer", email: "alice@acme.example.com" }], total: 1 },
    });

    const postSpy = vi.spyOn(api.apiClient, "post").mockResolvedValue({
      data: {
        suggested_category: "billing",
        suggested_priority: "urgent",
        sentiment: "angry",
        is_urgent_flagged: true,
        confidence: 0.78,
        provider_used: "fallback_rules",
        model_name: "deterministic-v1",
        is_fallback: true,
        reasoning: "Rule-based classification chose category='billing', priority='urgent'.",
      },
    });

    render(
      <AuthProvider initialUser={customerUser} skipInitialRefresh>
        <MemoryRouter initialEntries={["/tickets/new"]}>
          <Routes>
            <Route path="/tickets/new" element={<CreateTicketPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    fireEvent.change(screen.getByLabelText(/Subject \/ Title/i), {
      target: { value: "Billing invoice failed" },
    });
    fireEvent.change(screen.getByLabelText(/Description/i), {
      target: { value: "Production outage blocking billing invoice payment!" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Predict Category & Priority/i })
    );

    expect(
      await screen.findByText(/Fallback Rules \(No External LLM\)/i)
    ).toBeInTheDocument();
    expect(postSpy).toHaveBeenCalledWith("/ai/predict", {
      title: "Billing invoice failed",
      description: "Production outage blocking billing invoice payment!",
    });

    fireEvent.click(screen.getByRole("button", { name: /Apply Suggestions/i }));
    expect(
      (screen.getByLabelText(/^Category$/i) as HTMLSelectElement).value
    ).toBe("billing");
    expect(
      (screen.getByLabelText(/Priority \(Determines SLA Policy\)/i) as HTMLSelectElement)
        .value
    ).toBe("urgent");
  });

  it("allows staff to analyze ticket, view sentiment/urgency, edit reply draft, and copy without auto-sending", async () => {
    vi.spyOn(api.apiClient, "get").mockImplementation(async (url) => {
      if (url === "/tickets/ticket-1") {
        return { data: sampleTicket };
      }
      return { data: { items: [], total: 0 } };
    });

    const postSpy = vi.spyOn(api.apiClient, "post").mockResolvedValue({
      data: {
        id: "ai-1",
        ticket_id: "ticket-1",
        suggested_category: "billing",
        suggested_priority: "urgent",
        sentiment: "angry",
        is_urgent_flagged: true,
        suggested_reply: "Hi Alice, we are prioritizing your billing webhook outage.",
        confidence: 0.85,
        provider_used: "fallback_rules",
        model_name: "deterministic-v1",
        is_fallback: true,
        reasoning: "Detected angry sentiment and outage trigger.",
        created_at: "2026-12-12T10:00:00Z",
      },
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
      await screen.findByText(/AI Support Assistant \(Advisory\)/i)
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Analyze Ticket/i }));

    expect(await screen.findByText(/Sentiment: Angry/i)).toBeInTheDocument();
    expect(screen.getByText(/Urgent \/ Escalation Flag/i)).toBeInTheDocument();
    expect(screen.getByText(/Fallback Rules \(fallback_rules\)/i)).toBeInTheDocument();

    const draftBox = screen.getByLabelText(
      /Editable Suggested Reply/i
    ) as HTMLTextAreaElement;
    expect(draftBox.value).toContain("prioritizing your billing webhook outage");

    // Agent edits draft before copying into public reply box; still never auto-sent
    fireEvent.change(draftBox, {
      target: { value: "Edited draft: Issue mitigated, please retry." },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Use Draft in Public Reply/i })
    );

    const replyBox = screen.getByLabelText(
      /Write a public reply/i
    ) as HTMLTextAreaElement;
    expect(replyBox.value).toBe("Edited draft: Issue mitigated, please retry.");
    expect(postSpy).toHaveBeenCalledTimes(1); // Comment endpoint was NOT called automatically
  });

  it("shows clean error alert if AI prediction fails", async () => {
    vi.spyOn(api.apiClient, "get").mockResolvedValue({
      data: { items: [], total: 0 },
    });
    vi.spyOn(api.apiClient, "post").mockRejectedValue(
      new Error("AI service unavailable.")
    );

    render(
      <AuthProvider initialUser={customerUser} skipInitialRefresh>
        <MemoryRouter initialEntries={["/tickets/new"]}>
          <Routes>
            <Route path="/tickets/new" element={<CreateTicketPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    fireEvent.change(screen.getByLabelText(/Subject \/ Title/i), {
      target: { value: "Need help with export" },
    });
    fireEvent.change(screen.getByLabelText(/Description/i), {
      target: { value: "Export fails every morning." },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Predict Category & Priority/i })
    );

    expect(
      await screen.findByText(/AI service unavailable/i)
    ).toBeInTheDocument();
  });
});

describe("Day 6 Analytics Dashboard Integration", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    if (typeof globalThis.ResizeObserver === "undefined") {
      globalThis.ResizeObserver = class ResizeObserver {
        observe() {}
        unobserve() {}
        disconnect() {}
      };
    }
  });

  it("renders analytics metrics and hides workload from customer users", async () => {
    vi.spyOn(api.apiClient, "get").mockResolvedValue({
      data: { ...sampleAnalytics, scope_company_id: "comp-1", agent_workload: [] },
    });

    render(
      <AuthProvider initialUser={customerUser} skipInitialRefresh>
        <MemoryRouter initialEntries={["/dashboard"]}>
          <DashboardPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText("75.0%")).toBeInTheDocument();
    expect(screen.getByText("4.5h")).toBeInTheDocument();
    expect(screen.queryByText(/Workload/i)).not.toBeInTheDocument();
  });

  it("renders agent workload table for staff users", async () => {
    vi.spyOn(api.apiClient, "get").mockResolvedValue({
      data: sampleAnalytics,
    });

    render(
      <AuthProvider initialUser={agentUser} skipInitialRefresh>
        <MemoryRouter initialEntries={["/dashboard"]}>
          <DashboardPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(await screen.findByText(/My Workload Summary/i)).toBeInTheDocument();
    expect(screen.getByText("Jordan Lee")).toBeInTheDocument();
  });
});
