import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Database,
  RefreshCw,
  Server,
  Zap,
} from "lucide-react";
import { API_BASE_URL, fetchHealth } from "../services/api";
import type { HealthResponse } from "../types/health";

interface StatusTileProps {
  title: string;
  status: "ok" | "error" | "loading";
  detail: string;
  icon: typeof Server;
}

function StatusTile({ title, status, detail, icon: Icon }: StatusTileProps) {
  const badgeStyles =
    status === "ok"
      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
      : status === "error"
      ? "bg-rose-50 text-rose-700 border-rose-200"
      : "bg-slate-100 text-slate-700 border-slate-200";

  const label =
    status === "ok" ? "Healthy" : status === "error" ? "Unavailable" : "Checking";

  return (
    <div className="rounded-xl bg-white border border-slate-200 p-5 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
            <Icon className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
            <p className="text-xs text-slate-500 mt-0.5">{detail}</p>
          </div>
        </div>

        <span
          className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium ${badgeStyles}`}
        >
          {status === "ok" && <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />}
          {status === "error" && <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />}
          <span>{label}</span>
        </span>
      </div>
    </div>
  );
}

export function FoundationStatusPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const data = await fetchHealth();
      setHealth(data);
    } catch (err) {
      setHealth(null);
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Unable to reach the FastAPI backend health endpoint."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  const backendStatus = loading ? "loading" : health?.status === "ok" ? "ok" : "error";
  const dbStatus = loading
    ? "loading"
    : health?.checks.database === "ok"
    ? "ok"
    : "error";
  const redisStatus = loading
    ? "loading"
    : health?.checks.redis === "ok"
    ? "ok"
    : "error";

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight">
            System Health &amp; Foundation
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Verifying live communication between React, FastAPI, PostgreSQL, and Redis.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadHealth()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-blue-700 disabled:opacity-60"
        >
          <RefreshCw
            className={`h-4 w-4 ${loading ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>Refresh Status</span>
        </button>
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 flex items-start gap-3"
        >
          <AlertCircle className="h-5 w-5 shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <p className="font-semibold">Backend Connection Failed</p>
            <p className="mt-0.5 text-rose-700">
              {errorMessage} (Target: <code>{API_BASE_URL}/health</code>)
            </p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <StatusTile
          title="FastAPI Backend"
          status={backendStatus}
          detail={
            health
              ? `${health.service} (${health.environment})`
              : `Endpoint: ${API_BASE_URL}/health`
          }
          icon={Server}
        />
        <StatusTile
          title="PostgreSQL 16"
          status={dbStatus}
          detail="Primary multi-tenant transactional database"
          icon={Database}
        />
        <StatusTile
          title="Redis 7"
          status={redisStatus}
          detail="Celery broker, locks & rate limiting"
          icon={Zap}
        />
      </div>

      <section className="rounded-xl bg-white border border-slate-200 p-6 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900">
          Upcoming Milestones (Days 2–7)
        </h2>
        <p className="text-sm text-slate-600 mt-1">
          Day 1 establishes the infrastructure shell. Core domain modules follow in
          subsequent stages:
        </p>
        <ul className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm text-slate-700">
          <li className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <span className="font-medium text-slate-900">Day 2:</span> Authentication,
            RBAC, Tenant Isolation &amp; Companies/Contacts
          </li>
          <li className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <span className="font-medium text-slate-900">Day 3:</span> Ticket State
            Machine, Round-Robin, Comments &amp; Optimistic Locking
          </li>
          <li className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <span className="font-medium text-slate-900">Day 4:</span> SLA Engine,
            Celery Workers, Attachments &amp; Notifications
          </li>
          <li className="rounded-lg bg-slate-50 border border-slate-200 p-3">
            <span className="font-medium text-slate-900">Days 5–7:</span> Role
            Dashboards, Modular AI, Analytics &amp; Full Verification
          </li>
        </ul>
      </section>
    </div>
  );
}
