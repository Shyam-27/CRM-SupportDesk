import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Inbox,
  PlusCircle,
  ShieldAlert,
  Ticket as TicketIcon,
  Users,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { StatCard } from "../components/StatCard";
import { TicketTable } from "../components/TicketTable";
import { useAuth } from "../context/AuthContext";
import { getDashboardAnalytics } from "../services/ai";
import { extractApiError } from "../services/api";
import type { AnalyticsDashboardResponse } from "../types/ai";
import type { TicketCategory, TicketPriority, TicketStatus } from "../types/ticket";

const STATUS_LABELS: Record<TicketStatus, string> = {
  new: "New",
  open: "Open",
  in_progress: "In Progress",
  waiting_on_customer: "Waiting",
  resolved: "Resolved",
  closed: "Closed",
};

const PRIORITY_LABELS: Record<TicketPriority, string> = {
  urgent: "Urgent",
  high: "High",
  medium: "Medium",
  low: "Low",
};

const CATEGORY_LABELS: Record<TicketCategory, string> = {
  billing: "Billing",
  technical: "Technical",
  account: "Account",
  bug: "Bug",
  feature_request: "Feature Request",
  general: "General",
};

export function DashboardPage() {
  const { user } = useAuth();
  const [analytics, setAnalytics] = useState<AnalyticsDashboardResponse | null>(
    null
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const loadDashboard = async () => {
      if (!user) return;
      setLoading(true);
      setError(null);
      try {
        const data = await getDashboardAnalytics({ trend_days: 14 });
        if (!active) return;
        setAnalytics(data);
      } catch (err) {
        if (!active) return;
        setError(extractApiError(err, "Failed to load dashboard analytics.").message);
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadDashboard();
    return () => {
      active = false;
    };
  }, [user]);

  const statusChartData = useMemo(
    () =>
      (analytics?.tickets_by_status ?? []).map((item) => ({
        name: STATUS_LABELS[item.status],
        count: item.count,
      })),
    [analytics]
  );

  const priorityChartData = useMemo(
    () =>
      (analytics?.tickets_by_priority ?? []).map((item) => ({
        name: PRIORITY_LABELS[item.priority],
        open: item.open_count,
        total: item.count,
      })),
    [analytics]
  );

  const categoryChartData = useMemo(
    () =>
      (analytics?.tickets_by_category ?? []).map((item) => ({
        name: CATEGORY_LABELS[item.category],
        count: item.count,
      })),
    [analytics]
  );

  const trendChartData = useMemo(
    () =>
      (analytics?.ticket_trends ?? []).map((pt) => ({
        date: pt.date.slice(5),
        Created: pt.created_count,
        Resolved: pt.resolved_count,
      })),
    [analytics]
  );

  if (!user) return null;

  const avgHoursLabel =
    analytics?.avg_resolution_hours != null
      ? `${analytics.avg_resolution_hours.toFixed(1)}h`
      : "—";
  const totalBreaches =
    (analytics?.first_response_breaches ?? 0) +
    (analytics?.resolution_breaches ?? 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            {user.role === "customer" && "Customer Support Portal"}
            {user.role === "agent" && "Agent Support Console"}
            {user.role === "team_lead" && "Team Lead Operations Dashboard"}
            {user.role === "admin" && "System Administration Overview"}
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Welcome back, {user.full_name}.{" "}
            {analytics
              ? `Real-time metrics across ${analytics.total_tickets} scoped ticket${
                  analytics.total_tickets === 1 ? "" : "s"
                }.`
              : "Loading live operational metrics..."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/tickets/new"
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 shadow-sm"
          >
            <PlusCircle className="h-4 w-4" aria-hidden="true" />
            <span>New Ticket</span>
          </Link>
          {user.role === "agent" && (
            <Link
              to="/tickets?queue=unassigned"
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              <Inbox className="h-4 w-4" aria-hidden="true" />
              <span>Unassigned Queue</span>
            </Link>
          )}
          {(user.role === "team_lead" || user.role === "admin") && (
            <Link
              to="/sla-breaches"
              className="inline-flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-sm font-medium text-rose-800 hover:bg-rose-100"
            >
              <ShieldAlert className="h-4 w-4" aria-hidden="true" />
              <span>SLA Breaches ({totalBreaches})</span>
            </Link>
          )}
          {user.role === "admin" && (
            <Link
              to="/admin/users"
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              <Users className="h-4 w-4" aria-hidden="true" />
              <span>Manage Users</span>
            </Link>
          )}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((idx) => (
            <div
              key={idx}
              className="h-28 animate-pulse rounded-xl border border-slate-200 bg-white p-5"
            />
          ))}
        </div>
      ) : (
        analytics && (
          <>
            {/* Top-level KPI Summary Row */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <StatCard
                title="Open Tickets"
                value={analytics.open_tickets}
                subtitle={`${analytics.total_tickets} total tickets`}
                icon={TicketIcon}
                tone="blue"
              />
              <StatCard
                title="SLA Compliance"
                value={`${analytics.sla_compliance_percentage.toFixed(1)}%`}
                subtitle={`${analytics.first_response_breaches} 1st-resp • ${analytics.resolution_breaches} res breaches`}
                icon={
                  totalBreaches > 0 ? AlertTriangle : CheckCircle2
                }
                tone={totalBreaches > 0 ? "amber" : "emerald"}
              />
              <StatCard
                title="Resolved & Closed"
                value={analytics.resolved_tickets + analytics.closed_tickets}
                subtitle={`${analytics.resolved_tickets} resolved • ${analytics.closed_tickets} closed`}
                icon={CheckCircle2}
                tone="emerald"
              />
              <StatCard
                title="Avg Resolution Time"
                value={avgHoursLabel}
                subtitle="Calendar UTC resolution average"
                icon={Clock}
                tone="slate"
              />
            </div>

            {/* Primary Charts */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-base font-semibold text-slate-900">
                  Tickets by Status
                </h2>
                <p className="text-xs text-slate-500 mb-4">
                  Workflow stage breakdown
                </p>
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={statusChartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#2563eb" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>

              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-base font-semibold text-slate-900">
                  Tickets by Priority
                </h2>
                <p className="text-xs text-slate-500 mb-4">
                  Open vs total tickets grouped by SLA priority
                </p>
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={priorityChartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Legend />
                      <Bar
                        dataKey="open"
                        name="Open"
                        fill="#0284c7"
                        radius={[4, 4, 0, 0]}
                      />
                      <Bar
                        dataKey="total"
                        name="Total"
                        fill="#94a3b8"
                        radius={[4, 4, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>
            </div>

            {/* Category Breakdown & 14-Day Trend */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-base font-semibold text-slate-900">
                  Tickets by Category
                </h2>
                <p className="text-xs text-slate-500 mb-4">
                  Distribution across support domains
                </p>
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={categoryChartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#0d9488" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>

              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-base font-semibold text-slate-900">
                  14-Day Ticket Trend
                </h2>
                <p className="text-xs text-slate-500 mb-4">
                  Daily created vs resolved ticket volume
                </p>
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={trendChartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Legend />
                      <Line
                        type="monotone"
                        dataKey="Created"
                        stroke="#2563eb"
                        strokeWidth={2}
                        dot={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="Resolved"
                        stroke="#059669"
                        strokeWidth={2}
                        dot={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </section>
            </div>

            {/* Staff Agent Workload (hidden for customers) */}
            {user.role !== "customer" && (
              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex items-center justify-between mb-3">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">
                      {user.role === "agent"
                        ? "My Workload Summary"
                        : "Team Workload"}
                    </h2>
                    <p className="text-xs text-slate-500">
                      Open assignments, resolutions, and SLA breaches
                    </p>
                  </div>
                  {(user.role === "team_lead" || user.role === "admin") && (
                    <Link
                      to="/tickets?queue=unassigned"
                      className="text-xs font-medium text-blue-600 hover:underline"
                    >
                      Review Unassigned Queue
                    </Link>
                  )}
                </div>

                {analytics.agent_workload.length === 0 ? (
                  <p className="text-sm text-slate-500">
                    No support staff workload records found.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="min-w-full divide-y divide-slate-200 text-sm">
                      <thead>
                        <tr className="text-left text-xs uppercase text-slate-500">
                          <th className="py-2 pr-3">Staff Member</th>
                          <th className="py-2 pr-3">Availability</th>
                          <th className="py-2 pr-3">Open</th>
                          <th className="py-2 pr-3">Resolved</th>
                          <th className="py-2">SLA Breached</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {analytics.agent_workload.map((item) => (
                          <tr key={item.user_id}>
                            <td className="py-2.5 pr-3">
                              <p className="font-medium text-slate-900">
                                {item.full_name}
                              </p>
                              <p className="text-xs text-slate-500 capitalize">
                                {item.role.replace("_", " ")}
                              </p>
                            </td>
                            <td className="py-2.5 pr-3">
                              <span
                                className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${
                                  item.is_active && item.is_available
                                    ? "bg-emerald-50 text-emerald-700"
                                    : "bg-slate-100 text-slate-600"
                                }`}
                              >
                                {!item.is_active
                                  ? "Inactive"
                                  : item.is_available
                                    ? "Available"
                                    : "Unavailable"}
                              </span>
                            </td>
                            <td className="py-2.5 pr-3 font-semibold text-slate-800">
                              {item.open_tickets}
                            </td>
                            <td className="py-2.5 pr-3 text-emerald-700 font-medium">
                              {item.resolved_tickets}
                            </td>
                            <td className="py-2.5">
                              <span
                                className={
                                  item.breached_tickets > 0
                                    ? "font-semibold text-rose-700"
                                    : "text-slate-600"
                                }
                              >
                                {item.breached_tickets}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            )}

            {/* Recent Activity */}
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900">
                  Recent Ticket Activity
                </h2>
                <Link
                  to="/tickets"
                  className="text-sm font-medium text-blue-600 hover:underline"
                >
                  View all tickets
                </Link>
              </div>
              <TicketTable
                tickets={analytics.recent_activity}
                showCompany={user.role !== "customer"}
                emptyMessage="No recent tickets found."
              />
            </section>
          </>
        )
      )}
    </div>
  );
}
