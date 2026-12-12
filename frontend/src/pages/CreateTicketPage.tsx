import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertCircle, ArrowLeft, Paperclip, Sparkles } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { predictTicketDraft } from "../services/ai";
import { extractApiError } from "../services/api";
import { listCompanies, listContacts } from "../services/crm";
import { createTicket, uploadAttachment } from "../services/tickets";
import type { AIDraftPrediction } from "../types/ai";
import type { Company, Contact } from "../types/crm";
import type { TicketCategory, TicketPriority } from "../types/ticket";

const ALLOWED_EXTENSIONS_LABEL =
  ".log, .txt, .json, .csv, .pcap, .pcapng, .zip, .tar, .gz, .tgz (max 5 MB)";

export function CreateTicketPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const isCustomer = user?.role === "customer";

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState<TicketCategory>("technical");
  const [priority, setPriority] = useState<TicketPriority>("medium");
  const [autoAssign, setAutoAssign] = useState(true);
  const [file, setFile] = useState<File | null>(null);

  const [companies, setCompanies] = useState<Company[]>([]);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [companyId, setCompanyId] = useState("");
  const [contactId, setContactId] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [prediction, setPrediction] = useState<AIDraftPrediction | null>(null);
  const [predicting, setPredicting] = useState(false);
  const [predictError, setPredictError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    if (isCustomer) {
      void listContacts({ is_active: true }).then((res) => {
        setContacts(res.items);
        if (user.contact_id) {
          setContactId(user.contact_id);
        } else if (res.items.length > 0) {
          setContactId(res.items[0].id);
        }
      });
    } else {
      void listCompanies({ is_active: true, limit: 100 }).then((res) => {
        setCompanies(res.items);
        if (res.items.length > 0) {
          setCompanyId(res.items[0].id);
        }
      });
    }
  }, [isCustomer, user]);

  useEffect(() => {
    if (isCustomer || !companyId) return;
    void listContacts({ company_id: companyId, is_active: true }).then((res) => {
      setContacts(res.items);
      setContactId(res.items[0]?.id ?? "");
    });
  }, [companyId, isCustomer]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    if (title.trim().length < 3) {
      setError("Title must be at least 3 characters.");
      return;
    }
    if (description.trim().length < 3) {
      setError("Description must be at least 3 characters.");
      return;
    }
    if (!isCustomer && !contactId) {
      setError("Please select a contact for this company.");
      return;
    }
    if (file && file.size > 5 * 1024 * 1024) {
      setError("Attachment exceeds the 5 MB maximum file size.");
      return;
    }

    setSubmitting(true);
    try {
      const created = await createTicket({
        title: title.trim(),
        description: description.trim(),
        category,
        priority,
        company_id: isCustomer ? undefined : companyId || undefined,
        contact_id: contactId || undefined,
        auto_assign: autoAssign,
      });

      if (file) {
        try {
          await uploadAttachment(created.id, file);
        } catch (uploadErr) {
          navigate(`/tickets/${created.id}`, {
            replace: true,
            state: {
              uploadWarning: extractApiError(
                uploadErr,
                "Ticket created, but attachment upload failed."
              ).message,
            },
          });
          return;
        }
      }

      navigate(`/tickets/${created.id}`, { replace: true });
    } catch (err) {
      setError(extractApiError(err, "Failed to create ticket.").message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-3xl space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <Link
            to="/tickets"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-blue-700 hover:underline mb-2"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Back to Tickets</span>
          </Link>
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight">
            Raise Support Ticket
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            {isCustomer
              ? "Your ticket is scoped strictly to your company and initializes an SLA tracker immediately."
              : "Create a ticket on behalf of a customer contact."}
          </p>
        </div>
      </div>

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-5"
      >
        {error && (
          <div
            role="alert"
            className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800 flex items-start gap-2"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        {!isCustomer && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="ticket-company"
                className="block text-sm font-medium text-slate-700"
              >
                Company
              </label>
              <select
                id="ticket-company"
                value={companyId}
                onChange={(e) => setCompanyId(e.target.value)}
                required
                className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
              >
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="ticket-contact"
                className="block text-sm font-medium text-slate-700"
              >
                Contact
              </label>
              <select
                id="ticket-contact"
                value={contactId}
                onChange={(e) => setContactId(e.target.value)}
                required
                className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
              >
                {contacts.length === 0 && (
                  <option value="">No active contacts for company</option>
                )}
                {contacts.map((ct) => (
                  <option key={ct.id} value={ct.id}>
                    {ct.full_name} ({ct.email})
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        <div>
          <label
            htmlFor="ticket-title"
            className="block text-sm font-medium text-slate-700"
          >
            Subject / Title
          </label>
          <input
            id="ticket-title"
            type="text"
            required
            minLength={3}
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Brief summary of the issue"
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label
              htmlFor="ticket-category"
              className="block text-sm font-medium text-slate-700"
            >
              Category
            </label>
            <select
              id="ticket-category"
              value={category}
              onChange={(e) => setCategory(e.target.value as TicketCategory)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
            >
              <option value="technical">Technical</option>
              <option value="billing">Billing</option>
              <option value="account">Account</option>
              <option value="bug">Bug</option>
              <option value="feature_request">Feature Request</option>
              <option value="general">General</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="ticket-priority"
              className="block text-sm font-medium text-slate-700"
            >
              Priority (Determines SLA Policy)
            </label>
            <select
              id="ticket-priority"
              value={priority}
              onChange={(e) => setPriority(e.target.value as TicketPriority)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
            >
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="urgent">Urgent</option>
            </select>
          </div>
        </div>

        <div>
          <label
            htmlFor="ticket-description"
            className="block text-sm font-medium text-slate-700"
          >
            Description
          </label>
          <textarea
            id="ticket-description"
            required
            rows={5}
            minLength={3}
            maxLength={10000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Include steps to reproduce, timestamps, or error details..."
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-blue-600 focus:outline-none"
          />
        </div>

        {/* AI Advisory Triage Suggestion */}
        <div className="rounded-lg border border-blue-200 bg-blue-50/50 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-blue-600" aria-hidden="true" />
              <span className="text-sm font-semibold text-slate-900">
                AI Category &amp; Priority Suggestion
              </span>
            </div>
            <button
              type="button"
              disabled={predicting || title.trim().length < 3 || description.trim().length < 3}
              onClick={async () => {
                setPredicting(true);
                setPredictError(null);
                try {
                  const res = await predictTicketDraft({
                    title: title.trim(),
                    description: description.trim(),
                  });
                  setPrediction(res);
                } catch (err) {
                  setPredictError(
                    extractApiError(err, "Unable to predict category and priority.").message
                  );
                } finally {
                  setPredicting(false);
                }
              }}
              className="rounded-lg border border-blue-300 bg-white px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-50 disabled:opacity-50"
            >
              {predicting ? "Analyzing..." : "Predict Category & Priority"}
            </button>
          </div>

          {predictError && (
            <p className="text-xs text-rose-700" role="alert">
              {predictError}
            </p>
          )}

          {prediction ? (
            <div className="space-y-2 text-xs text-slate-700">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-full bg-white border border-slate-200 px-2.5 py-0.5 font-medium">
                  Suggested Category:{" "}
                  <strong className="capitalize">
                    {prediction.suggested_category.replace("_", " ")}
                  </strong>
                </span>
                <span className="rounded-full bg-white border border-slate-200 px-2.5 py-0.5 font-medium">
                  Suggested Priority:{" "}
                  <strong className="capitalize">{prediction.suggested_priority}</strong>
                </span>
                <span className="rounded-full bg-slate-100 border border-slate-200 px-2.5 py-0.5 text-slate-700">
                  {prediction.is_fallback
                    ? "Fallback Rules (No External LLM)"
                    : `AI (${prediction.model_name ?? prediction.provider_used})`}
                </span>
              </div>
              <p className="text-slate-600">{prediction.reasoning}</p>
              <div className="flex items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => {
                    setCategory(prediction.suggested_category);
                    setPriority(prediction.suggested_priority);
                  }}
                  className="rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  Apply Suggestions
                </button>
                <span className="text-[11px] text-slate-500">
                  Advisory only — you can apply or adjust fields manually above.
                </span>
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-600">
              Enter a subject and description, then click &ldquo;Predict Category &amp; Priority&rdquo;
              for an advisory classification suggestion.
            </p>
          )}
        </div>

        <div>
          <label
            htmlFor="ticket-attachment"
            className="block text-sm font-medium text-slate-700"
          >
            Optional Attachment
          </label>
          <p id="attachment-help" className="text-xs text-slate-500 mt-0.5">
            Allowed formats: {ALLOWED_EXTENSIONS_LABEL}
          </p>
          <div className="mt-2 flex items-center gap-3">
            <Paperclip className="h-4 w-4 text-slate-400 shrink-0" aria-hidden="true" />
            <input
              id="ticket-attachment"
              type="file"
              aria-describedby="attachment-help"
              accept=".log,.txt,.json,.csv,.pcap,.pcapng,.zip,.tar,.gz,.tgz"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="block w-full text-sm text-slate-700 file:mr-3 file:rounded-lg file:border file:border-slate-300 file:bg-slate-50 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-slate-700 hover:file:bg-slate-100"
            />
          </div>
        </div>

        <div className="flex items-center gap-2">
          <input
            id="ticket-auto-assign"
            type="checkbox"
            checked={autoAssign}
            onChange={(e) => setAutoAssign(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-blue-600"
          />
          <label
            htmlFor="ticket-auto-assign"
            className="text-sm text-slate-700"
          >
            Auto-assign to an available support agent (round-robin)
          </label>
        </div>

        <div className="pt-2 flex items-center justify-end gap-3 border-t border-slate-100">
          <Link
            to="/tickets"
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </Link>
          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg bg-blue-600 px-5 py-2 text-sm font-semibold text-white shadow-sm hover:bg-blue-700 disabled:opacity-60"
          >
            {submitting ? "Submitting..." : "Submit Ticket"}
          </button>
        </div>
      </form>
    </div>
  );
}
