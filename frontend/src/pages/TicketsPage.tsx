import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PlusCircle, Search } from "lucide-react";
import { TicketTable } from "../components/TicketTable";
import { useAuth } from "../context/AuthContext";
import { extractApiError } from "../services/api";
import { listTickets } from "../services/tickets";
import type { TicketPriority, TicketStatus, TicketSummary } from "../types/ticket";

const PAGE_SIZE = 20;

export function TicketsPage() {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  const [searchInput, setSearchInput] = useState(searchParams.get("q") ?? "");
  const [statusFilter, setStatusFilter] = useState<string>(
    searchParams.get("status") ?? ""
  );
  const [priorityFilter, setPriorityFilter] = useState<string>(
    searchParams.get("priority") ?? ""
  );
  const [breachOnly, setBreachOnly] = useState(
    searchParams.get("sla_breached") === "true"
  );
  const [queueMode, setQueueMode] = useState<"all" | "mine" | "unassigned">(
    (searchParams.get("queue") as "all" | "mine" | "unassigned") || "all"
  );
  const [page, setPage] = useState(0);

  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const isCustomer = user?.role === "customer";

  const loadTickets = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listTickets({
        q: searchParams.get("q") || undefined,
        status: (statusFilter || undefined) as TicketStatus | undefined,
        priority: (priorityFilter || undefined) as TicketPriority | undefined,
        sla_breached: breachOnly ? true : undefined,
        assigned_to_id:
          !isCustomer && queueMode === "mine" && user ? user.id : undefined,
        unassigned: !isCustomer && queueMode === "unassigned" ? true : undefined,
        skip: page * PAGE_SIZE,
        limit: PAGE_SIZE,
      });
      setTickets(data.items);
      setTotal(data.total);
    } catch (err) {
      setError(extractApiError(err, "Failed to load tickets.").message);
    } finally {
      setLoading(false);
    }
  }, [
    breachOnly,
    isCustomer,
    page,
    priorityFilter,
    queueMode,
    searchParams,
    statusFilter,
    user,
  ]);

  useEffect(() => {
    void loadTickets();
  }, [loadTickets]);

  const handleSearchSubmit = (e: FormEvent) => {
    e.preventDefault();
    setPage(0);
    const next = new URLSearchParams(searchParams);
    if (searchInput.trim()) {
      next.set("q", searchInput.trim());
    } else {
      next.delete("q");
    }
    setSearchParams(next);
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight">
            {isCustomer ? "Company Support Tickets" : "Ticket Queue"}
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            {isCustomer
              ? "View and manage tickets belonging strictly to your company."
              : "Filter, claim, assign, and resolve support tickets across companies."}
          </p>
        </div>

        <Link
          to="/tickets/new"
          className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-blue-700 self-start"
        >
          <PlusCircle className="h-4 w-4" aria-hidden="true" />
          <span>Raise Ticket</span>
        </Link>
      </div>

      <search className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
        <form
          onSubmit={handleSearchSubmit}
          className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end"
        >
          <div className="md:col-span-5">
            <label
              htmlFor="ticket-search"
              className="block text-xs font-medium text-slate-600 mb-1"
            >
              Search ticket #, title, or description
            </label>
            <div className="flex gap-2">
              <input
                id="ticket-search"
                type="search"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="TCK-0001 or keyword..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
              >
                <Search className="h-4 w-4" aria-hidden="true" />
                <span>Search</span>
              </button>
            </div>
          </div>

          <div className="md:col-span-3">
            <label
              htmlFor="filter-status"
              className="block text-xs font-medium text-slate-600 mb-1"
            >
              Status
            </label>
            <select
              id="filter-status"
              value={statusFilter}
              onChange={(e) => {
                setPage(0);
                setStatusFilter(e.target.value);
              }}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
            >
              <option value="">All Statuses</option>
              <option value="new">New</option>
              <option value="open">Open</option>
              <option value="in_progress">In Progress</option>
              <option value="waiting_on_customer">Waiting on Customer</option>
              <option value="resolved">Resolved</option>
              <option value="closed">Closed</option>
            </select>
          </div>

          <div className="md:col-span-2">
            <label
              htmlFor="filter-priority"
              className="block text-xs font-medium text-slate-600 mb-1"
            >
              Priority
            </label>
            <select
              id="filter-priority"
              value={priorityFilter}
              onChange={(e) => {
                setPage(0);
                setPriorityFilter(e.target.value);
              }}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
            >
              <option value="">All Priorities</option>
              <option value="urgent">Urgent</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>

          <div className="md:col-span-2 flex items-center gap-2 pb-2">
            <input
              id="filter-sla-breached"
              type="checkbox"
              checked={breachOnly}
              onChange={(e) => {
                setPage(0);
                setBreachOnly(e.target.checked);
              }}
              className="h-4 w-4 rounded border-slate-300 text-blue-600"
            />
            <label
              htmlFor="filter-sla-breached"
              className="text-sm text-slate-700 font-medium"
            >
              SLA Breached
            </label>
          </div>
        </form>

        {!isCustomer && (
          <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
            <span className="text-xs font-medium text-slate-500 mr-1">
              Queue Scope:
            </span>
            {(
              [
                { key: "all", label: "All Tickets" },
                { key: "mine", label: "Assigned to Me" },
                { key: "unassigned", label: "Unassigned" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => {
                  setPage(0);
                  setQueueMode(tab.key);
                }}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium border ${
                  queueMode === tab.key
                    ? "bg-blue-50 text-blue-700 border-blue-200"
                    : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        )}
      </search>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading tickets...
        </div>
      ) : (
        <TicketTable tickets={tickets} showCompany={!isCustomer} />
      )}

      <div className="flex items-center justify-between text-xs text-slate-600">
        <span>
          Showing {tickets.length} of {total} tickets
        </span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={page === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium disabled:opacity-50"
          >
            Previous
          </button>
          <span>
            Page {page + 1} of {totalPages}
          </span>
          <button
            type="button"
            disabled={page + 1 >= totalPages}
            onClick={() => setPage((p) => p + 1)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium disabled:opacity-50"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
