import { useCallback, useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { PriorityBadge } from "../components/StatusBadges";
import { extractApiError } from "../services/api";
import { listSlaPolicies, updateSlaPolicy } from "../services/crm";
import type { SLAPolicy } from "../types/crm";
import type { TicketPriority } from "../types/ticket";

const PRIORITY_RANK: Record<TicketPriority, number> = {
  urgent: 0,
  high: 1,
  medium: 2,
  low: 3,
};

interface PolicyDraft {
  name: string;
  first_response_minutes: number;
  resolution_minutes: number;
  is_active: boolean;
}

export function AdminSLAPoliciesPage() {
  const [policies, setPolicies] = useState<SLAPolicy[]>([]);
  const [drafts, setDrafts] = useState<Record<string, PolicyDraft>>({});
  const [loading, setLoading] = useState(true);
  const [savingPriority, setSavingPriority] = useState<TicketPriority | null>(
    null
  );
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const loadPolicies = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await listSlaPolicies();
      const sorted = [...items].sort(
        (a, b) => PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority]
      );
      setPolicies(sorted);
      const nextDrafts: Record<string, PolicyDraft> = {};
      for (const policy of sorted) {
        nextDrafts[policy.priority] = {
          name: policy.name,
          first_response_minutes: policy.first_response_minutes,
          resolution_minutes: policy.resolution_minutes,
          is_active: policy.is_active,
        };
      }
      setDrafts(nextDrafts);
    } catch (err) {
      setError(extractApiError(err, "Failed to load SLA policies.").message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPolicies();
  }, [loadPolicies]);

  const updateDraft = (
    priority: TicketPriority,
    patch: Partial<PolicyDraft>
  ) => {
    setDrafts((prev) => ({
      ...prev,
      [priority]: {
        ...prev[priority],
        ...patch,
      },
    }));
  };

  const handleSave = async (priority: TicketPriority) => {
    const draft = drafts[priority];
    if (!draft) return;
    setError(null);
    setBanner(null);

    if (
      draft.first_response_minutes < 1 ||
      draft.resolution_minutes < draft.first_response_minutes
    ) {
      setError(
        "Resolution minutes must be greater than or equal to first-response minutes (both >= 1)."
      );
      return;
    }

    setSavingPriority(priority);
    try {
      const updated = await updateSlaPolicy(priority, draft);
      setPolicies((prev) =>
        prev.map((p) => (p.priority === priority ? updated : p))
      );
      setBanner(
        `Updated "${updated.name}" (${updated.priority}). Existing open tickets retain their creation-time SLA snapshots.`
      );
    } catch (err) {
      setError(extractApiError(err, "Failed to update SLA policy.").message);
    } finally {
      setSavingPriority(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
          <ShieldCheck className="h-6 w-6 text-blue-600" aria-hidden="true" />
          <span>SLA Policy Configuration</span>
        </h1>
        <p className="text-sm text-slate-600 mt-1">
          Configure 24/7 UTC first-response and resolution targets per ticket
          priority. Updates apply to newly created tickets without mutating
          existing ticket SLA snapshots.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {banner && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {banner}
        </div>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading SLA policies...
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {policies.map((policy) => {
            const draft = drafts[policy.priority];
            if (!draft) return null;
            const saving = savingPriority === policy.priority;
            return (
              <section
                key={policy.id}
                className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4"
              >
                <div className="flex items-center justify-between">
                  <PriorityBadge priority={policy.priority} />
                  <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                    <input
                      type="checkbox"
                      checked={draft.is_active}
                      onChange={(e) =>
                        updateDraft(policy.priority, {
                          is_active: e.target.checked,
                        })
                      }
                    />
                    <span>Active Policy</span>
                  </label>
                </div>

                <div>
                  <label
                    htmlFor={`policy-name-${policy.priority}`}
                    className="block text-xs font-medium text-slate-700 mb-1"
                  >
                    Policy Name
                  </label>
                  <input
                    id={`policy-name-${policy.priority}`}
                    type="text"
                    value={draft.name}
                    onChange={(e) =>
                      updateDraft(policy.priority, { name: e.target.value })
                    }
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label
                      htmlFor={`policy-fr-${policy.priority}`}
                      className="block text-xs font-medium text-slate-700 mb-1"
                    >
                      First Response (minutes)
                    </label>
                    <input
                      id={`policy-fr-${policy.priority}`}
                      type="number"
                      min={1}
                      value={draft.first_response_minutes}
                      onChange={(e) =>
                        updateDraft(policy.priority, {
                          first_response_minutes: Number(e.target.value) || 0,
                        })
                      }
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor={`policy-res-${policy.priority}`}
                      className="block text-xs font-medium text-slate-700 mb-1"
                    >
                      Resolution (minutes)
                    </label>
                    <input
                      id={`policy-res-${policy.priority}`}
                      type="number"
                      min={1}
                      value={draft.resolution_minutes}
                      onChange={(e) =>
                        updateDraft(policy.priority, {
                          resolution_minutes: Number(e.target.value) || 0,
                        })
                      }
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    />
                  </div>
                </div>

                <div className="flex items-center justify-between pt-2 border-t border-slate-100">
                  <span className="text-xs text-slate-500">
                    Updated {new Date(policy.updated_at).toLocaleString()}
                  </span>
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => void handleSave(policy.priority)}
                    className="rounded-lg bg-blue-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                  >
                    {saving ? "Saving..." : "Save Policy"}
                  </button>
                </div>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
