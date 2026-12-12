import {
  AlertTriangle,
  CheckCircle2,
  CircleDot,
  Clock,
  PauseCircle,
  ShieldAlert,
  Sparkles,
  XCircle,
} from "lucide-react";
import type {
  SLATrackingSummary,
  TicketPriority,
  TicketStatus,
} from "../types/ticket";

const STATUS_CONFIG: Record<
  TicketStatus,
  { label: string; classes: string; icon: typeof CircleDot }
> = {
  new: {
    label: "New",
    classes: "bg-sky-50 text-sky-700 border-sky-200",
    icon: Sparkles,
  },
  open: {
    label: "Open",
    classes: "bg-blue-50 text-blue-700 border-blue-200",
    icon: CircleDot,
  },
  in_progress: {
    label: "In Progress",
    classes: "bg-indigo-50 text-indigo-700 border-indigo-200",
    icon: Clock,
  },
  waiting_on_customer: {
    label: "Waiting on Customer",
    classes: "bg-amber-50 text-amber-800 border-amber-200",
    icon: PauseCircle,
  },
  resolved: {
    label: "Resolved",
    classes: "bg-emerald-50 text-emerald-700 border-emerald-200",
    icon: CheckCircle2,
  },
  closed: {
    label: "Closed",
    classes: "bg-slate-100 text-slate-700 border-slate-300",
    icon: XCircle,
  },
};

const PRIORITY_CONFIG: Record<
  TicketPriority,
  { label: string; classes: string }
> = {
  low: {
    label: "Low",
    classes: "bg-slate-100 text-slate-700 border-slate-200",
  },
  medium: {
    label: "Medium",
    classes: "bg-blue-50 text-blue-700 border-blue-200",
  },
  high: {
    label: "High",
    classes: "bg-orange-50 text-orange-800 border-orange-200",
  },
  urgent: {
    label: "Urgent",
    classes: "bg-rose-50 text-rose-800 border-rose-200",
  },
};

export function TicketStatusBadge({ status }: { status: TicketStatus }) {
  const cfg = STATUS_CONFIG[status];
  const Icon = cfg.icon;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium ${cfg.classes}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{cfg.label}</span>
    </span>
  );
}

export function PriorityBadge({ priority }: { priority: TicketPriority }) {
  const cfg = PRIORITY_CONFIG[priority];
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${cfg.classes}`}
    >
      {priority === "urgent" && (
        <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      )}
      <span>{cfg.label}</span>
    </span>
  );
}

export function SLABadge({ sla }: { sla: SLATrackingSummary | null }) {
  if (!sla) {
    return (
      <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-600">
        No SLA
      </span>
    );
  }

  if (sla.first_response_breached || sla.resolution_breached) {
    const kind =
      sla.first_response_breached && sla.resolution_breached
        ? "FR + Res Breached"
        : sla.first_response_breached
        ? "FR Breached"
        : "Resolution Breached";
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-800">
        <ShieldAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{kind}</span>
      </span>
    );
  }

  if (sla.is_paused) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800">
        <PauseCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>SLA Paused</span>
      </span>
    );
  }

  if (sla.resolved_at) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>Met</span>
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
      <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>On Track</span>
    </span>
  );
}
