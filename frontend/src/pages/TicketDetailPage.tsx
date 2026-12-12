import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  Download,
  Lock,
  MessageSquare,
  Paperclip,
  RefreshCw,
  RotateCcw,
  Sparkles,
  UserCheck,
} from "lucide-react";
import { ConfirmDialog } from "../components/ConfirmDialog";
import {
  PriorityBadge,
  SLABadge,
  TicketStatusBadge,
} from "../components/StatusBadges";
import { useAuth } from "../context/AuthContext";
import {
  analyzeTicket,
  listTicketAnalyses,
  suggestTicketReply,
} from "../services/ai";
import { extractApiError } from "../services/api";
import { listUsers } from "../services/crm";
import {
  addComment,
  assignTicket,
  closeTicket,
  downloadAttachment,
  getTicket,
  reopenTicket,
  updateTicket,
  uploadAttachment,
} from "../services/tickets";
import type { AIAnalysisItem, SentimentType } from "../types/ai";
import type { UserProfile } from "../types/auth";
import type {
  TicketCategory,
  TicketDetail,
  TicketPriority,
  TicketStatus,
} from "../types/ticket";

const SENTIMENT_STYLES: Record<
  SentimentType,
  { label: string; classes: string }
> = {
  angry: {
    label: "Angry",
    classes: "bg-rose-100 text-rose-800 border-rose-300",
  },
  frustrated: {
    label: "Frustrated",
    classes: "bg-amber-100 text-amber-900 border-amber-300",
  },
  neutral: {
    label: "Neutral",
    classes: "bg-slate-100 text-slate-700 border-slate-300",
  },
  positive: {
    label: "Positive",
    classes: "bg-emerald-50 text-emerald-700 border-emerald-200",
  },
};

const ALLOWED_NEXT_STATUSES: Record<TicketStatus, TicketStatus[]> = {
  new: ["open", "in_progress"],
  open: ["in_progress", "waiting_on_customer", "resolved"],
  in_progress: ["open", "waiting_on_customer", "resolved"],
  waiting_on_customer: ["open", "in_progress", "resolved"],
  resolved: ["open", "closed"],
  closed: [],
};

const STATUS_LABELS: Record<TicketStatus, string> = {
  new: "New",
  open: "Open",
  in_progress: "In Progress",
  waiting_on_customer: "Waiting on Customer",
  resolved: "Resolved",
  closed: "Closed",
};

export function TicketDetailPage() {
  const { ticketId } = useParams<{ ticketId: string }>();
  const { user } = useAuth();
  const location = useLocation();

  const [ticket, setTicket] = useState<TicketDetail | null>(null);
  const [agents, setAgents] = useState<UserProfile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [conflictBanner, setConflictBanner] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(
    (location.state as { uploadWarning?: string } | null)?.uploadWarning ?? null
  );

  // Staff edit state
  const [nextStatus, setNextStatus] = useState<TicketStatus>("open");
  const [nextPriority, setNextPriority] = useState<TicketPriority>("medium");
  const [nextCategory, setNextCategory] = useState<TicketCategory>("general");
  const [selectedAgentId, setSelectedAgentId] = useState("");
  const [savingMeta, setSavingMeta] = useState(false);

  // Comment state
  const [commentBody, setCommentBody] = useState("");
  const [isInternalNote, setIsInternalNote] = useState(false);
  const [postingComment, setPostingComment] = useState(false);

  // Attachment state
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);

  // Reopen / Close state
  const [reopenReason, setReopenReason] = useState("");
  const [showReopenBox, setShowReopenBox] = useState(false);
  const [confirmCloseOpen, setConfirmCloseOpen] = useState(false);
  const [lifecycleBusy, setLifecycleBusy] = useState(false);

  // Staff AI Assistant state
  const [latestAnalysis, setLatestAnalysis] = useState<AIAnalysisItem | null>(
    null
  );
  const [aiDraftText, setAiDraftText] = useState("");
  const [aiTone, setAiTone] = useState<
    "professional" | "empathetic" | "concise"
  >("professional");
  const [aiBusy, setAiBusy] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);

  const isCustomer = user?.role === "customer";
  const isLeadOrAdmin = user?.role === "team_lead" || user?.role === "admin";

  const loadTicket = useCallback(async () => {
    if (!ticketId) return;
    setLoading(true);
    setError(null);
    setConflictBanner(null);
    try {
      const data = await getTicket(ticketId);
      setTicket(data);
      setNextStatus(data.status);
      setNextPriority(data.priority);
      setNextCategory(data.category);
      setSelectedAgentId(data.assigned_to_id ?? "");
    } catch (err) {
      setError(extractApiError(err, "Unable to load ticket.").message);
    } finally {
      setLoading(false);
    }
  }, [ticketId]);

  useEffect(() => {
    void loadTicket();
  }, [loadTicket]);

  useEffect(() => {
    if (!ticketId || !user || isCustomer) return;
    let active = true;
    void listTicketAnalyses(ticketId, { limit: 1 })
      .then((res) => {
        if (!active || !Array.isArray(res?.items) || res.items.length === 0) {
          return;
        }
        const latest = res.items[0];
        setLatestAnalysis(latest);
        if (latest.suggested_reply) {
          setAiDraftText(latest.suggested_reply);
        }
      })
      .catch(() => {
        // Keep ticket view clean if prior AI history is unavailable
      });
    return () => {
      active = false;
    };
  }, [isCustomer, ticketId, user]);

  useEffect(() => {
    if (!isLeadOrAdmin) return;
    void listUsers({ role: "agent", is_active: true, limit: 100 }).then((res) => {
      setAgents(res.items);
    });
  }, [isLeadOrAdmin]);

  const handleError = (err: unknown, fallback: string) => {
    const parsed = extractApiError(err, fallback);
    if (parsed.status === 409) {
      setConflictBanner(parsed.message);
    } else {
      setActionMessage(parsed.message);
    }
  };

  const handleUpdateTicket = async (e: FormEvent) => {
    e.preventDefault();
    if (!ticket) return;
    setSavingMeta(true);
    setConflictBanner(null);
    setActionMessage(null);
    try {
      const updated = await updateTicket(ticket.id, {
        version: ticket.version,
        status: nextStatus,
        priority: nextPriority,
        category: nextCategory,
      });
      setTicket(updated);
      setActionMessage("Ticket updated.");
    } catch (err) {
      handleError(err, "Failed to update ticket.");
    } finally {
      setSavingMeta(false);
    }
  };

  const handleAssign = async (mode: "manual" | "round_robin" | "claim") => {
    if (!ticket) return;
    setSavingMeta(true);
    setConflictBanner(null);
    setActionMessage(null);
    try {
      const updated = await assignTicket(ticket.id, {
        version: ticket.version,
        mode,
        agent_id: mode === "manual" ? selectedAgentId : undefined,
      });
      setTicket(updated);
      setNextStatus(updated.status);
      setSelectedAgentId(updated.assigned_to_id ?? "");
      setActionMessage("Ticket assignment updated.");
    } catch (err) {
      handleError(err, "Failed to assign ticket.");
    } finally {
      setSavingMeta(false);
    }
  };

  const handlePostComment = async (e: FormEvent) => {
    e.preventDefault();
    if (!ticket || !commentBody.trim()) return;
    setPostingComment(true);
    setActionMessage(null);
    try {
      await addComment(ticket.id, commentBody.trim(), !isCustomer && isInternalNote);
      setCommentBody("");
      setIsInternalNote(false);
      await loadTicket();
    } catch (err) {
      handleError(err, "Failed to post reply.");
    } finally {
      setPostingComment(false);
    }
  };

  const handleUploadAttachment = async (e: FormEvent) => {
    e.preventDefault();
    if (!ticket || !uploadFile) return;
    setUploading(true);
    setActionMessage(null);
    try {
      await uploadAttachment(ticket.id, uploadFile);
      setUploadFile(null);
      await loadTicket();
    } catch (err) {
      handleError(err, "Attachment upload rejected.");
    } finally {
      setUploading(false);
    }
  };

  const handleReopen = async (e: FormEvent) => {
    e.preventDefault();
    if (!ticket) return;
    setLifecycleBusy(true);
    setActionMessage(null);
    try {
      const updated = await reopenTicket(
        ticket.id,
        ticket.version,
        reopenReason.trim() || undefined
      );
      setTicket(updated);
      setNextStatus(updated.status);
      setShowReopenBox(false);
      setReopenReason("");
      setActionMessage("Ticket reopened.");
    } catch (err) {
      handleError(err, "Unable to reopen ticket.");
    } finally {
      setLifecycleBusy(false);
    }
  };

  const handleCloseConfirm = async () => {
    if (!ticket) return;
    setLifecycleBusy(true);
    setActionMessage(null);
    try {
      const updated = await closeTicket(ticket.id, ticket.version);
      setTicket(updated);
      setNextStatus(updated.status);
      setConfirmCloseOpen(false);
      setActionMessage("Ticket closed.");
    } catch (err) {
      setConfirmCloseOpen(false);
      handleError(err, "Unable to close ticket.");
    } finally {
      setLifecycleBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Loading ticket details...
      </div>
    );
  }

  if (error || !ticket) {
    return (
      <div className="space-y-4">
        <Link
          to="/tickets"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-blue-700 hover:underline"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Back to Tickets</span>
        </Link>
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
        >
          {error ?? "Ticket not found."}
        </div>
      </div>
    );
  }

  const validNextStatuses = [
    ticket.status,
    ...ALLOWED_NEXT_STATUSES[ticket.status],
  ];
  const sla = ticket.sla_tracking;

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/tickets"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-blue-700 hover:underline mb-2"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Back to Tickets</span>
        </Link>

        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-mono font-semibold text-blue-700">
                {ticket.ticket_number}
              </span>
              <TicketStatusBadge status={ticket.status} />
              <PriorityBadge priority={ticket.priority} />
              <SLABadge sla={sla} />
              <span className="text-xs text-slate-500">
                v{ticket.version}
              </span>
            </div>
            <h1 className="text-2xl font-bold text-slate-900 mt-1">
              {ticket.title}
            </h1>
          </div>

          {ticket.status === "resolved" && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setShowReopenBox((prev) => !prev)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Reopen (7-day window)</span>
              </button>
              <button
                type="button"
                onClick={() => setConfirmCloseOpen(true)}
                className="rounded-lg bg-slate-800 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-900"
              >
                Close Ticket
              </button>
            </div>
          )}
        </div>
      </div>

      {conflictBanner && (
        <div
          role="alert"
          className="rounded-xl border border-amber-300 bg-amber-50 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
        >
          <div className="flex items-start gap-2 text-sm text-amber-900">
            <AlertCircle className="h-5 w-5 shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <p className="font-semibold">Concurrent Update Detected</p>
              <p>{conflictBanner}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => void loadTicket()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-2 text-xs font-semibold text-white hover:bg-amber-700 shrink-0"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Reload Latest</span>
          </button>
        </div>
      )}

      {actionMessage && (
        <div
          role="status"
          className="rounded-xl border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900"
        >
          {actionMessage}
        </div>
      )}

      {showReopenBox && ticket.status === "resolved" && (
        <form
          onSubmit={(e) => void handleReopen(e)}
          className="rounded-xl border border-blue-200 bg-white p-4 shadow-sm space-y-3"
        >
          <label
            htmlFor="reopen-reason"
            className="block text-sm font-medium text-slate-800"
          >
            Reason for reopening (allowed within 7 days of resolution)
          </label>
          <input
            id="reopen-reason"
            type="text"
            value={reopenReason}
            onChange={(e) => setReopenReason(e.target.value)}
            placeholder="Describe why the issue needs further attention..."
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowReopenBox(false)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={lifecycleBusy}
              className="rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
            >
              {lifecycleBusy ? "Reopening..." : "Confirm Reopen"}
            </button>
          </div>
        </form>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">
              Issue Description
            </h2>
            <p className="mt-3 text-sm text-slate-800 whitespace-pre-wrap leading-relaxed">
              {ticket.description}
            </p>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide flex items-center gap-2">
                <MessageSquare className="h-4 w-4 text-blue-600" aria-hidden="true" />
                <span>Conversation ({ticket.comments.length})</span>
              </h2>
            </div>

            {ticket.comments.length === 0 ? (
              <p className="text-sm text-slate-500">No comments posted yet.</p>
            ) : (
              <ul className="space-y-3">
                {ticket.comments.map((comment) => (
                  <li
                    key={comment.id}
                    className={`rounded-xl border p-4 ${
                      comment.is_internal
                        ? "border-amber-300 bg-amber-50/70"
                        : "border-slate-200 bg-slate-50/50"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-slate-900">
                          {comment.author_name}
                        </span>
                        <span className="rounded bg-slate-200/70 px-1.5 py-0.5 text-[11px] font-medium text-slate-700">
                          {comment.author_role}
                        </span>
                        {comment.is_internal && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-900">
                            <Lock className="h-3 w-3" aria-hidden="true" />
                            <span>Internal Note (Staff Only)</span>
                          </span>
                        )}
                      </div>
                      <span className="text-xs text-slate-500">
                        {new Date(comment.created_at).toLocaleString()}
                      </span>
                    </div>
                    <p className="mt-2 text-sm text-slate-800 whitespace-pre-wrap">
                      {comment.body}
                    </p>
                  </li>
                ))}
              </ul>
            )}

            {ticket.status !== "closed" && (
              <form
                onSubmit={(e) => void handlePostComment(e)}
                className="pt-4 border-t border-slate-200 space-y-3"
              >
                {!isCustomer && (
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setIsInternalNote(false)}
                      className={`rounded-lg px-3 py-1.5 text-xs font-semibold border ${
                        !isInternalNote
                          ? "bg-blue-50 text-blue-700 border-blue-200"
                          : "bg-white text-slate-600 border-slate-200"
                      }`}
                    >
                      Public Reply
                    </button>
                    <button
                      type="button"
                      onClick={() => setIsInternalNote(true)}
                      className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-semibold border ${
                        isInternalNote
                          ? "bg-amber-100 text-amber-900 border-amber-300"
                          : "bg-white text-slate-600 border-slate-200"
                      }`}
                    >
                      <Lock className="h-3 w-3" aria-hidden="true" />
                      <span>Internal Note (Staff Only)</span>
                    </button>
                  </div>
                )}

                <div>
                  <label
                    htmlFor="comment-body"
                    className="block text-xs font-medium text-slate-600 mb-1"
                  >
                    {!isCustomer && isInternalNote
                      ? "Write an internal note (never visible to customers)"
                      : "Write a public reply"}
                  </label>
                  <textarea
                    id="comment-body"
                    rows={3}
                    required
                    value={commentBody}
                    onChange={(e) => setCommentBody(e.target.value)}
                    placeholder={
                      !isCustomer && isInternalNote
                        ? "Add internal investigation notes..."
                        : "Reply to the thread..."
                    }
                    className={`block w-full rounded-lg border px-3 py-2 text-sm focus:outline-none ${
                      !isCustomer && isInternalNote
                        ? "border-amber-300 bg-amber-50/40 focus:border-amber-600"
                        : "border-slate-300 focus:border-blue-600"
                    }`}
                  />
                </div>

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={postingComment || !commentBody.trim()}
                    className={`rounded-lg px-4 py-2 text-xs font-semibold text-white disabled:opacity-60 ${
                      !isCustomer && isInternalNote
                        ? "bg-amber-700 hover:bg-amber-800"
                        : "bg-blue-600 hover:bg-blue-700"
                    }`}
                  >
                    {postingComment
                      ? "Posting..."
                      : !isCustomer && isInternalNote
                      ? "Add Internal Note"
                      : "Send Reply"}
                  </button>
                </div>
              </form>
            )}
          </section>

          {!isCustomer && (
            <section
              aria-label="AI Support Assistant"
              className="rounded-xl border border-blue-200 bg-white p-6 shadow-sm space-y-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide flex items-center gap-2">
                  <Sparkles
                    className="h-4 w-4 text-blue-600"
                    aria-hidden="true"
                  />
                  <span>AI Support Assistant (Advisory)</span>
                </h2>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Reply tone"
                    value={aiTone}
                    onChange={(e) =>
                      setAiTone(
                        e.target.value as
                          | "professional"
                          | "empathetic"
                          | "concise"
                      )
                    }
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  >
                    <option value="professional">Professional Tone</option>
                    <option value="empathetic">Empathetic Tone</option>
                    <option value="concise">Concise Tone</option>
                  </select>
                  <button
                    type="button"
                    disabled={aiBusy}
                    onClick={async () => {
                      setAiBusy(true);
                      setAiError(null);
                      try {
                        const res = await analyzeTicket(ticket.id);
                        setLatestAnalysis(res);
                        setAiDraftText(res.suggested_reply ?? "");
                      } catch (err) {
                        setAiError(
                          extractApiError(err, "AI analysis failed.").message
                        );
                      } finally {
                        setAiBusy(false);
                      }
                    }}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    {aiBusy ? "Running..." : "Analyze Ticket"}
                  </button>
                  <button
                    type="button"
                    disabled={aiBusy}
                    onClick={async () => {
                      setAiBusy(true);
                      setAiError(null);
                      try {
                        const res = await suggestTicketReply(ticket.id, {
                          tone: aiTone,
                        });
                        setLatestAnalysis(res);
                        setAiDraftText(res.suggested_reply ?? "");
                      } catch (err) {
                        setAiError(
                          extractApiError(
                            err,
                            "Reply suggestion failed."
                          ).message
                        );
                      } finally {
                        setAiBusy(false);
                      }
                    }}
                    className="rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                  >
                    {aiBusy ? "Generating..." : "Suggest Reply"}
                  </button>
                </div>
              </div>

              {aiError && (
                <div
                  role="alert"
                  className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800"
                >
                  {aiError}
                </div>
              )}

              {latestAnalysis ? (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    {latestAnalysis.sentiment && (
                      <span
                        className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-semibold ${
                          SENTIMENT_STYLES[latestAnalysis.sentiment].classes
                        }`}
                      >
                        Sentiment:{" "}
                        {SENTIMENT_STYLES[latestAnalysis.sentiment].label}
                      </span>
                    )}
                    {latestAnalysis.is_urgent_flagged && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-rose-300 bg-rose-100 px-2.5 py-0.5 font-semibold text-rose-900">
                        <AlertTriangle
                          className="h-3 w-3"
                          aria-hidden="true"
                        />
                        <span>Urgent / Escalation Flag</span>
                      </span>
                    )}
                    {latestAnalysis.suggested_category && (
                      <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-medium text-slate-700">
                        Category:{" "}
                        <span className="capitalize">
                          {latestAnalysis.suggested_category.replace("_", " ")}
                        </span>
                      </span>
                    )}
                    {latestAnalysis.suggested_priority && (
                      <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-medium text-slate-700">
                        Priority:{" "}
                        <span className="capitalize">
                          {latestAnalysis.suggested_priority}
                        </span>
                      </span>
                    )}
                    <span className="rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-slate-700">
                      {latestAnalysis.is_fallback
                        ? `Fallback Rules (${latestAnalysis.provider_used})`
                        : `Gemini (${latestAnalysis.model_name ?? latestAnalysis.provider_used})`}
                    </span>
                    {latestAnalysis.confidence != null && (
                      <span className="text-slate-500">
                        Confidence: {Math.round(latestAnalysis.confidence * 100)}%
                      </span>
                    )}
                  </div>

                  {latestAnalysis.reasoning && (
                    <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg p-3">
                      {latestAnalysis.reasoning}
                    </p>
                  )}

                  <div className="space-y-2">
                    <label
                      htmlFor="ai-draft-reply"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Editable Suggested Reply (review &amp; edit before sending;
                      never auto-sent)
                    </label>
                    <textarea
                      id="ai-draft-reply"
                      rows={5}
                      value={aiDraftText}
                      onChange={(e) => setAiDraftText(e.target.value)}
                      className="block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-800 focus:border-blue-600 focus:outline-none"
                    />
                    <div className="flex justify-end">
                      <button
                        type="button"
                        disabled={!aiDraftText.trim() || ticket.status === "closed"}
                        onClick={() => {
                          setIsInternalNote(false);
                          setCommentBody(aiDraftText);
                          setActionMessage(
                            "AI draft copied to the public reply box below. Review and click Send Reply when ready."
                          );
                        }}
                        className="rounded-lg border border-blue-300 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-50"
                      >
                        Use Draft in Public Reply
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <p className="text-xs text-slate-600">
                  Run &ldquo;Analyze Ticket&rdquo; or &ldquo;Suggest Reply&rdquo; to inspect
                  sentiment, urgency flags, and draft a response using only
                  non-internal messages from this company.
                </p>
              )}
            </section>
          )}

          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
            <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide flex items-center gap-2">
              <Paperclip className="h-4 w-4 text-blue-600" aria-hidden="true" />
              <span>Attachments ({ticket.attachments.length})</span>
            </h2>

            {ticket.attachments.length === 0 ? (
              <p className="text-sm text-slate-500">No attachments uploaded.</p>
            ) : (
              <ul className="divide-y divide-slate-100 border border-slate-200 rounded-lg">
                {ticket.attachments.map((att) => (
                  <li
                    key={att.id}
                    className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm"
                  >
                    <div className="min-w-0">
                      <p className="font-medium text-slate-900 truncate">
                        {att.original_filename}
                      </p>
                      <p className="text-xs text-slate-500">
                        {(att.file_size_bytes / 1024).toFixed(1)} KB &middot;{" "}
                        {att.content_type}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        void downloadAttachment(
                          ticket.id,
                          att.id,
                          att.original_filename
                        )
                      }
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 shrink-0"
                    >
                      <Download className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Download</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {ticket.status !== "closed" && (
              <form
                onSubmit={(e) => void handleUploadAttachment(e)}
                className="flex flex-col sm:flex-row sm:items-center gap-3 pt-2"
              >
                <input
                  type="file"
                  aria-label="Select attachment file"
                  accept=".log,.txt,.json,.csv,.pcap,.pcapng,.zip,.tar,.gz,.tgz"
                  onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                  className="block w-full text-xs text-slate-700 file:mr-3 file:rounded-lg file:border file:border-slate-300 file:bg-slate-50 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-slate-700"
                />
                <button
                  type="submit"
                  disabled={!uploadFile || uploading}
                  className="rounded-lg bg-slate-800 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-900 disabled:opacity-50 shrink-0"
                >
                  {uploading ? "Uploading..." : "Upload File"}
                </button>
              </form>
            )}
          </section>
        </div>

        <aside className="space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3 text-sm">
            <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">
              Ticket Details
            </h2>
            <dl className="space-y-2 text-xs">
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Company</dt>
                <dd className="font-medium text-slate-900">{ticket.company_name}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Contact</dt>
                <dd className="font-medium text-slate-900">{ticket.contact_name}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Category</dt>
                <dd className="font-medium text-slate-900">{ticket.category}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Assignee</dt>
                <dd className="font-medium text-slate-900">
                  {ticket.assigned_to_name ?? "Unassigned"}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Reopened Count</dt>
                <dd className="font-medium text-slate-900">{ticket.reopened_count}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Created</dt>
                <dd className="text-slate-700">
                  {new Date(ticket.created_at).toLocaleString()}
                </dd>
              </div>
              {ticket.resolved_at && (
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">Resolved</dt>
                  <dd className="text-slate-700">
                    {new Date(ticket.resolved_at).toLocaleString()}
                  </dd>
                </div>
              )}
            </dl>
          </section>

          {sla && (
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
              <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">
                SLA Deadlines ({sla.policy_name})
              </h2>
              <dl className="space-y-2 text-xs">
                <div>
                  <dt className="text-slate-500">First Response Due</dt>
                  <dd className="font-medium text-slate-900">
                    {new Date(sla.first_response_due_at).toLocaleString()}
                    {sla.first_response_breached && (
                      <span className="ml-1.5 text-rose-700 font-semibold">
                        (Breached)
                      </span>
                    )}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">Resolution Due</dt>
                  <dd className="font-medium text-slate-900">
                    {new Date(sla.resolution_due_at).toLocaleString()}
                    {sla.resolution_breached && (
                      <span className="ml-1.5 text-rose-700 font-semibold">
                        (Breached)
                      </span>
                    )}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-500">Paused Seconds</dt>
                  <dd className="font-medium text-slate-900">
                    {Math.round(sla.total_paused_seconds / 60)} min
                  </dd>
                </div>
              </dl>
            </section>
          )}

          {!isCustomer && ticket.status !== "closed" && (
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
              <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">
                Staff Workflow Controls
              </h2>

              <form onSubmit={(e) => void handleUpdateTicket(e)} className="space-y-3">
                <div>
                  <label
                    htmlFor="edit-status"
                    className="block text-xs font-medium text-slate-600 mb-1"
                  >
                    Status
                  </label>
                  <select
                    id="edit-status"
                    value={nextStatus}
                    onChange={(e) => setNextStatus(e.target.value as TicketStatus)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    {validNextStatuses.map((st) => (
                      <option key={st} value={st}>
                        {STATUS_LABELS[st]}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="edit-priority"
                    className="block text-xs font-medium text-slate-600 mb-1"
                  >
                    Priority
                  </label>
                  <select
                    id="edit-priority"
                    value={nextPriority}
                    onChange={(e) => setNextPriority(e.target.value as TicketPriority)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="urgent">Urgent</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="edit-category"
                    className="block text-xs font-medium text-slate-600 mb-1"
                  >
                    Category
                  </label>
                  <select
                    id="edit-category"
                    value={nextCategory}
                    onChange={(e) => setNextCategory(e.target.value as TicketCategory)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                  >
                    <option value="technical">Technical</option>
                    <option value="billing">Billing</option>
                    <option value="account">Account</option>
                    <option value="bug">Bug</option>
                    <option value="feature_request">Feature Request</option>
                    <option value="general">General</option>
                  </select>
                </div>

                <button
                  type="submit"
                  disabled={savingMeta}
                  className="w-full rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
                >
                  {savingMeta ? "Saving..." : "Save Workflow Changes"}
                </button>
              </form>

              <div className="pt-3 border-t border-slate-200 space-y-2">
                <p className="text-xs font-medium text-slate-600">Assignment</p>
                {user?.role === "agent" && !ticket.assigned_to_id && (
                  <button
                    type="button"
                    disabled={savingMeta}
                    onClick={() => void handleAssign("claim")}
                    className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg border border-blue-300 bg-blue-50 px-3 py-2 text-xs font-semibold text-blue-700 hover:bg-blue-100"
                  >
                    <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Claim Ticket</span>
                  </button>
                )}

                {isLeadOrAdmin && (
                  <>
                    <div className="flex gap-2">
                      <select
                        aria-label="Select agent to assign"
                        value={selectedAgentId}
                        onChange={(e) => setSelectedAgentId(e.target.value)}
                        className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs"
                      >
                        <option value="">Select agent...</option>
                        {agents.map((ag) => (
                          <option key={ag.id} value={ag.id}>
                            {ag.full_name} {ag.is_available ? "" : "(Busy)"}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        disabled={!selectedAgentId || savingMeta}
                        onClick={() => void handleAssign("manual")}
                        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        Assign
                      </button>
                    </div>
                    <button
                      type="button"
                      disabled={savingMeta}
                      onClick={() => void handleAssign("round_robin")}
                      className="w-full rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs font-semibold text-blue-700 hover:bg-blue-100"
                    >
                      Round-Robin Assign
                    </button>
                  </>
                )}
              </div>
            </section>
          )}

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
            <h2 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">
              Audit History
            </h2>
            <ul className="space-y-2 text-xs">
              {ticket.history.map((entry) => (
                <li
                  key={entry.id}
                  className="border-l-2 border-slate-200 pl-3 py-0.5"
                >
                  <p className="font-medium text-slate-800">
                    {entry.event_type.replace(/_/g, " ")}
                    {entry.new_value ? ` → ${entry.new_value}` : ""}
                  </p>
                  <p className="text-slate-500">
                    {entry.actor_name ?? "System"} &middot;{" "}
                    {new Date(entry.created_at).toLocaleString()}
                  </p>
                </li>
              ))}
            </ul>
          </section>
        </aside>
      </div>

      <ConfirmDialog
        open={confirmCloseOpen}
        title="Close Ticket Permanently?"
        message="Closing a resolved ticket is terminal. Closed tickets cannot be reopened."
        confirmLabel="Close Ticket"
        tone="danger"
        busy={lifecycleBusy}
        onConfirm={() => void handleCloseConfirm()}
        onCancel={() => setConfirmCloseOpen(false)}
      />
    </div>
  );
}
