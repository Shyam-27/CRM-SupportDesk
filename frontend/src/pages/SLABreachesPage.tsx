import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ShieldAlert } from "lucide-react";
import { PriorityBadge, TicketStatusBadge } from "../components/StatusBadges";
import { extractApiError } from "../services/api";
import { listSlaBreaches } from "../services/crm";
import type { TicketSLAStatus } from "../types/crm";

export function SLABreachesPage() {
  const [breachType, setBreachType] = useState<
    "" | "first_response" | "resolution"
  >("");
  const [items, setItems] = useState<TicketSLAStatus[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadBreaches = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listSlaBreaches({
        breach_type: breachType || undefined,
        limit: 100,
      });
      setItems(data.items);
      setTotal(data.total);
    } catch (err) {
      setError(extractApiError(err, "Failed to load SLA breaches.").message);
    } finally {
      setLoading(false);
    }
  }, [breachType]);

  useEffect(() => {
    void loadBreaches();
  }, [loadBreaches]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            <ShieldAlert className="h-6 w-6 text-rose-600" aria-hidden="true" />
            <span>SLA Breach Report</span>
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Monitor tickets that breached first-response or resolution SLA
            deadlines ({total} total).
          </p>
        </div>

        <div className="flex items-center gap-2">
          <label
            htmlFor="breach-filter"
            className="text-xs font-medium text-slate-600"
          >
            Breach Type
          </label>
          <select
            id="breach-filter"
            value={breachType}
            onChange={(e) =>
              setBreachType(
                e.target.value as "" | "first_response" | "resolution"
              )
            }
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">All Breaches</option>
            <option value="first_response">First Response Breached</option>
            <option value="resolution">Resolution Breached</option>
          </select>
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
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading SLA breach report...
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-8 text-center text-sm text-emerald-800">
          No SLA breaches match this filter.
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Ticket</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Priority / Policy</th>
                <th className="px-4 py-3">First Response SLA</th>
                <th className="px-4 py-3">Resolution SLA</th>
                <th className="px-4 py-3">Escalated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((item) => (
                <tr key={item.ticket_id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-semibold">
                    <Link
                      to={`/tickets/${item.ticket_id}`}
                      className="text-blue-700 hover:underline"
                    >
                      {item.ticket_number}
                    </Link>
                  </td>
                  <td className="px-4 py-3">
                    <TicketStatusBadge status={item.status} />
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-col gap-1 items-start">
                      <PriorityBadge priority={item.priority} />
                      <span className="text-xs text-slate-500">
                        {item.policy_name}
                      </span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <p
                      className={
                        item.first_response_breached
                          ? "font-semibold text-rose-700"
                          : "text-slate-700"
                      }
                    >
                      {item.first_response_breached ? "Breached" : "On Track"}
                    </p>
                    <p className="text-slate-500">
                      Due: {new Date(item.first_response_due_at).toLocaleString()}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <p
                      className={
                        item.resolution_breached
                          ? "font-semibold text-rose-700"
                          : "text-slate-700"
                      }
                    >
                      {item.resolution_breached ? "Breached" : "On Track"}
                      {item.is_paused && " (Paused)"}
                    </p>
                    <p className="text-slate-500">
                      Due: {new Date(item.resolution_due_at).toLocaleString()}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {item.escalated_at
                      ? new Date(item.escalated_at).toLocaleString()
                      : "Pending sweep"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
