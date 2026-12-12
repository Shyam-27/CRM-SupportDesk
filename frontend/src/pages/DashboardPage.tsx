import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Building2,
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
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { StatCard } from "../components/StatCard";
import { TicketTable } from "../components/TicketTable";
import { useAuth } from "../context/AuthContext";
import { extractApiError } from "../services/api";
import {
  listCompanies,
  listSlaBreaches,
  listSlaPolicies,
  listUsers,
} from "../services/crm";
import { listTickets } from "../services/tickets";
import type { UserProfile } from "../types/auth";
import type { Company, SLAPolicy, TicketSLAStatus } from "../types/crm";
import type { TicketPriority, TicketStatus, TicketSummary } from "../types/ticket";

const STATUS_ORDER: { key: TicketStatus; label: string }[] = [
  { key: "new", label: "New" },
  { key: "open", label: "Open" },
  { key: "in_progress", label: "In Progress" },
  { key: "waiting_on_customer", label: "Waiting" },
  { key: "resolved", label: "Resolved" },
  { key: "closed", label: "Closed" },
];

const PRIORITY_ORDER: { key: TicketPriority; label: string }[] = [
  { key: "urgent", label: "Urgent" },
  { key: "high", label: "High" },
  { key: "medium", label: "Medium" },
  { key: "low", label: "Low" },
];

function formatDurationHours(tickets: TicketSummary[]): string {
  const resolved = tickets.filter((t) => t.resolved_at);
  if (resolved.length === 0) return "—";
  const totalHours = resolved.reduce((acc, t) => {
    const start = new Date(t.created_at).getTime();
    const end = new Date(t.resolved_at!).getTime();
    return acc + Math.max(0, end - start) / 3_600_000;
  }, 0);
  return `${(totalHours / resolved.length).toFixed(1)}h`;
}

function computeCompliancePercent(tickets: TicketSummary[]): string {
  const withSla = tickets.filter((t) => t.sla_tracking);
  if (withSla.length === 0) return "100%";
  const compliant = withSla.filter(
    (t) =>
      !t.sla_tracking!.first_response_breached &&
      !t.sla_tracking!.resolution_breached
  ).length;
  return `${Math.round((compliant / withSla.length) * 100)}%`;
}

export function DashboardPage() {
  const { user } = useAuth();
  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [totalTickets, setTotalTickets] = useState(0);
  const [breaches, setBreaches] = useState<TicketSLAStatus[]>([]);
  const [totalBreaches, setTotalBreaches] = useState(0);
  const [staffUsers, setStaffUsers] = useState<UserProfile[]>([]);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [policies, setPolicies] = useState<SLAPolicy[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const loadDashboard = async () => {
      if (!user) return;
      setLoading(true);
      setError(null);
      try {
        const ticketPromise = listTickets({ limit: 200 });
        const staffPromise =
          user.role !== "customer"
            ? listUsers({ limit: 200 })
            : Promise.resolve(null);
        const breachPromise =
          user.role === "team_lead" || user.role === "admin"
            ? listSlaBreaches({ limit: 100 })
            : Promise.resolve(null);
        const companyPromise =
          user.role === "admin"
            ? listCompanies({ limit: 200 })
            : Promise.resolve(null);
        const policyPromise =
          user.role === "admin" ? listSlaPolicies() : Promise.resolve(null);

        const [
          ticketRes,
          staffRes,
          breachRes,
          companyRes,
          policyRes,
        ] = await Promise.all([
          ticketPromise,
          staffPromise,
          breachPromise,
          companyPromise,
          policyPromise,
        ]);

        if (!active) return;
        setTickets(ticketRes.items);
        setTotalTickets(ticketRes.total);
        if (staffRes) setStaffUsers(staffRes.items);
        if (breachRes) {
          setBreaches(breachRes.items);
          setTotalBreaches(breachRes.total);
        }
        if (companyRes) setCompanies(companyRes.items);
        if (policyRes) setPolicies(policyRes);
      } catch (err) {
        if (!active) return;
        setError(extractApiError(err, "Failed to load dashboard data.").message);
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadDashboard();
    return () => {
      active = false;
    };
  }, [user]);

  const openTickets = useMemo(
    () =>
      tickets.filter((t) => t.status !== "resolved" && t.status !== "closed"),
    [tickets]
  );

  const statusChartData = useMemo(
    () =>
      STATUS_ORDER.map((s) => ({
        name: s.label,
        count: tickets.filter((t) => t.status === s.key).length,
      })),
    [tickets]
  );

  const priorityChartData = useMemo(
    () =>
      PRIORITY_ORDER.map((p) => ({
        name: p.label,
        count: openTickets.filter((t) => t.priority === p.key).length,
      })),
    [openTickets]
  );

  const agentWorkload = useMemo(() => {
    const agents = staffUsers.filter(
      (u) => u.role === "agent" || u.role === "team_lead"
    );
    return agents.map((agent) => {
      const assignedOpen = openTickets.filter(
        (t) => t.assigned_to_id === agent.id
      );
      const breachedOpen = assignedOpen.filter(
        (t) =>
          t.sla_tracking?.first_response_breached ||
          t.sla_tracking?.resolution_breached
      );
      return {
        agent,
        openCount: assignedOpen.length,
        breachedCount: breachedOpen.length,
      };
    });
  }, [openTickets, staffUsers]);

  if (!user) return null;

  const myAssignedTickets = tickets.filter((t) => t.assigned_to_id === user.id);
  const unassignedOpenTickets = openTickets.filter((t) => !t.assigned_to_id);
  const myBreachedCount = myAssignedTickets.filter(
    (t) =>
      t.sla_tracking?.first_response_breached ||
      t.sla_tracking?.resolution_breached
  ).length;
  const waitingCount = tickets.filter(
    (t) => t.status === "waiting_on_customer"
  ).length;
  const resolvedCount = tickets.filter(
    (t) => t.status === "resolved" || t.status === "closed"
  ).length;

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
            {totalTickets > tickets.length
              ? `Showing metrics across the latest ${tickets.length} of ${totalTickets} tickets.`
              : `Live view across ${totalTickets} accessible ticket${totalTickets === 1 ? "" : "s"}.`}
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
              <span>Unassigned ({unassignedOpenTickets.length})</span>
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
        <>
          {/* Role-specific KPI row */}
          {user.role === "customer" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <StatCard
                title="Active Tickets"
                value={openTickets.length}
                subtitle={`${totalTickets} total company tickets`}
                icon={TicketIcon}
                tone="blue"
              />
              <StatCard
                title="Waiting on Your Reply"
                value={waitingCount}
                subtitle="SLA timer paused while waiting"
                icon={Clock}
                tone="amber"
              />
              <StatCard
                title="Resolved / Closed"
                value={resolvedCount}
                subtitle="Reopenable within 7 days of resolution"
                icon={CheckCircle2}
                tone="emerald"
              />
              <StatCard
                title="SLA Compliance"
                value={computeCompliancePercent(tickets)}
                subtitle="On-time response & resolution rate"
                icon={ShieldAlert}
                tone="slate"
              />
            </div>
          )}

          {user.role === "agent" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <StatCard
                title="Assigned to Me"
                value={
                  myAssignedTickets.filter(
                    (t) => t.status !== "resolved" && t.status !== "closed"
                  ).length
                }
                subtitle={`${myAssignedTickets.length} total assigned`}
                icon={TicketIcon}
                tone="blue"
              />
              <StatCard
                title="Unassigned Queue"
                value={unassignedOpenTickets.length}
                subtitle="Ready to claim"
                icon={Inbox}
                tone="amber"
              />
              <StatCard
                title="My Breached SLAs"
                value={myBreachedCount}
                subtitle="Needs immediate attention"
                icon={AlertTriangle}
                tone={myBreachedCount > 0 ? "rose" : "emerald"}
              />
              <StatCard
                title="Avg Resolution Time"
                value={formatDurationHours(tickets)}
                subtitle={`SLA compliance ${computeCompliancePercent(tickets)}`}
                icon={Clock}
                tone="slate"
              />
            </div>
          )}

          {user.role === "team_lead" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <StatCard
                title="Open Tickets"
                value={openTickets.length}
                subtitle={`${unassignedOpenTickets.length} unassigned`}
                icon={TicketIcon}
                tone="blue"
              />
              <StatCard
                title="SLA Breaches"
                value={totalBreaches}
                subtitle="First-response or resolution overdue"
                icon={ShieldAlert}
                tone={totalBreaches > 0 ? "rose" : "emerald"}
              />
              <StatCard
                title="SLA Compliance"
                value={computeCompliancePercent(tickets)}
                subtitle={`Avg resolution ${formatDurationHours(tickets)}`}
                icon={CheckCircle2}
                tone="emerald"
              />
              <StatCard
                title="Available Agents"
                value={
                  staffUsers.filter(
                    (u) => u.role === "agent" && u.is_active && u.is_available
                  ).length
                }
                subtitle={`of ${staffUsers.filter((u) => u.role === "agent").length} total agents`}
                icon={Users}
                tone="slate"
              />
            </div>
          )}

          {user.role === "admin" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <StatCard
                title="Total Tickets"
                value={totalTickets}
                subtitle={`${openTickets.length} currently open`}
                icon={TicketIcon}
                tone="blue"
              />
              <StatCard
                title="Active Companies"
                value={companies.filter((c) => c.is_active).length}
                subtitle={`${companies.length} total tenant accounts`}
                icon={Building2}
                tone="emerald"
              />
              <StatCard
                title="Active Users"
                value={staffUsers.filter((u) => u.is_active).length}
                subtitle={`${staffUsers.length} total accounts`}
                icon={Users}
                tone="slate"
              />
              <StatCard
                title="SLA Breaches"
                value={totalBreaches}
                subtitle={`${policies.filter((p) => p.is_active).length} active SLA policies`}
                icon={ShieldAlert}
                tone={totalBreaches > 0 ? "rose" : "emerald"}
              />
            </div>
          )}

          {/* Charts */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Tickets by Status
              </h2>
              <p className="text-xs text-slate-500 mb-4">
                Distribution across workflow stages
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
                Open Tickets by Priority
              </h2>
              <p className="text-xs text-slate-500 mb-4">
                Active unresolved tickets grouped by SLA priority
              </p>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={priorityChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Bar dataKey="count" fill="#0284c7" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>

          {/* Team Workload & Breaches for Team Lead / Admin */}
          {(user.role === "team_lead" || user.role === "admin") && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex items-center justify-between mb-3">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">
                      Team Workload
                    </h2>
                    <p className="text-xs text-slate-500">
                      Active open assignments and availability
                    </p>
                  </div>
                  <Link
                    to="/tickets?queue=unassigned"
                    className="text-xs font-medium text-blue-600 hover:underline"
                  >
                    Assign Unassigned ({unassignedOpenTickets.length})
                  </Link>
                </div>
                {agentWorkload.length === 0 ? (
                  <p className="text-sm text-slate-500">No support staff found.</p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="min-w-full divide-y divide-slate-200 text-sm">
                      <thead>
                        <tr className="text-left text-xs uppercase text-slate-500">
                          <th className="py-2 pr-3">Staff Member</th>
                          <th className="py-2 pr-3">Availability</th>
                          <th className="py-2 pr-3">Open Assigned</th>
                          <th className="py-2">SLA Breached</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {agentWorkload.map(({ agent, openCount, breachedCount }) => (
                          <tr key={agent.id}>
                            <td className="py-2.5 pr-3">
                              <p className="font-medium text-slate-900">
                                {agent.full_name}
                              </p>
                              <p className="text-xs text-slate-500 capitalize">
                                {agent.role.replace("_", " ")}
                              </p>
                            </td>
                            <td className="py-2.5 pr-3">
                              <span
                                className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${
                                  agent.is_active && agent.is_available
                                    ? "bg-emerald-50 text-emerald-700"
                                    : "bg-slate-100 text-slate-600"
                                }`}
                              >
                                {!agent.is_active
                                  ? "Inactive"
                                  : agent.is_available
                                    ? "Available"
                                    : "Unavailable"}
                              </span>
                            </td>
                            <td className="py-2.5 pr-3 font-semibold text-slate-800">
                              {openCount}
                            </td>
                            <td className="py-2.5">
                              <span
                                className={
                                  breachedCount > 0
                                    ? "font-semibold text-rose-700"
                                    : "text-slate-600"
                                }
                              >
                                {breachedCount}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex items-center justify-between mb-3">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">
                      Recent SLA Breaches
                    </h2>
                    <p className="text-xs text-slate-500">
                      Escalated overdue response or resolution deadlines
                    </p>
                  </div>
                  <Link
                    to="/sla-breaches"
                    className="text-xs font-medium text-blue-600 hover:underline"
                  >
                    View all
                  </Link>
                </div>
                {breaches.length === 0 ? (
                  <p className="text-sm text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg p-3">
                    No breached SLA tracking records right now.
                  </p>
                ) : (
                  <ul className="divide-y divide-slate-100 text-sm">
                    {breaches.slice(0, 5).map((item) => (
                      <li
                        key={item.ticket_id}
                        className="py-2.5 flex items-center justify-between gap-3"
                      >
                        <div>
                          <Link
                            to={`/tickets/${item.ticket_id}`}
                            className="font-semibold text-blue-700 hover:underline"
                          >
                            {item.ticket_number}
                          </Link>
                          <p className="text-xs text-slate-500">
                            Policy: {item.policy_name} • Priority:{" "}
                            <span className="capitalize">{item.priority}</span>
                          </p>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {item.first_response_breached && (
                            <span className="rounded-full bg-rose-50 border border-rose-200 px-2 py-0.5 text-xs font-medium text-rose-700">
                              1st Response
                            </span>
                          )}
                          {item.resolution_breached && (
                            <span className="rounded-full bg-rose-100 border border-rose-300 px-2 py-0.5 text-xs font-medium text-rose-800">
                              Resolution
                            </span>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          )}

          {/* Recent Ticket Activity */}
          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                {user.role === "agent"
                  ? "My Assigned & Active Tickets"
                  : "Recent Ticket Activity"}
              </h2>
              <Link
                to="/tickets"
                className="text-sm font-medium text-blue-600 hover:underline"
              >
                View all tickets
              </Link>
            </div>
            <TicketTable
              tickets={
                user.role === "agent"
                  ? myAssignedTickets.slice(0, 8)
                  : tickets.slice(0, 8)
              }
              showCompany={user.role !== "customer"}
              emptyMessage={
                user.role === "agent"
                  ? "You have no assigned tickets yet. Check the unassigned queue."
                  : "No tickets found yet."
              }
            />
          </section>
        </>
      )}
    </div>
  );
}
