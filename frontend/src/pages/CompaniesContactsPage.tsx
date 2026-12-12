import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Building2, Edit3, Plus, Search, Users } from "lucide-react";
import { PriorityBadge, TicketStatusBadge } from "../components/StatusBadges";
import { useAuth } from "../context/AuthContext";
import { extractApiError } from "../services/api";
import {
  createCompany,
  createContact,
  getCompany,
  getContactTickets,
  listCompanies,
  listContacts,
  updateCompany,
  updateContact,
} from "../services/crm";
import type {
  Company,
  Contact,
  ContactTicketSummary,
  PlanTier,
} from "../types/crm";

export function CompaniesContactsPage() {
  const { user } = useAuth();
  const isCustomer = user?.role === "customer";
  const isAdmin = user?.role === "admin";
  const isStaff = !isCustomer;

  const [companies, setCompanies] = useState<Company[]>([]);
  const [selectedCompany, setSelectedCompany] = useState<Company | null>(null);
  const [companyQuery, setCompanyQuery] = useState("");
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [selectedContact, setSelectedContact] = useState<Contact | null>(null);
  const [contactHistory, setContactHistory] = useState<ContactTicketSummary[]>(
    []
  );
  const [historyLoading, setHistoryLoading] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  // Admin Create/Edit Company Modal-like panel state
  const [companyFormMode, setCompanyFormMode] = useState<"create" | "edit" | null>(
    null
  );
  const [companyName, setCompanyName] = useState("");
  const [companyDomain, setCompanyDomain] = useState("");
  const [companyIndustry, setCompanyIndustry] = useState("");
  const [companyPlan, setCompanyPlan] = useState<PlanTier>("standard");
  const [companyActive, setCompanyActive] = useState(true);
  const [savingCompany, setSavingCompany] = useState(false);

  // Staff Create/Edit Contact form state
  const [contactFormMode, setContactFormMode] = useState<"create" | "edit" | null>(
    null
  );
  const [editingContactId, setEditingContactId] = useState<string | null>(null);
  const [contactName, setContactName] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [contactTitle, setContactTitle] = useState("");
  const [contactActive, setContactActive] = useState(true);
  const [savingContact, setSavingContact] = useState(false);

  const loadContactsForCompany = useCallback(async (companyId: string) => {
    try {
      const res = await listContacts({ company_id: companyId, limit: 100 });
      setContacts(res.items);
      setSelectedContact(null);
      setContactHistory([]);
    } catch (err) {
      setError(extractApiError(err, "Failed to load contacts.").message);
    }
  }, []);

  const loadCompanies = useCallback(
    async (searchText?: string) => {
      if (!user) return;
      setLoading(true);
      setError(null);
      try {
        if (isCustomer && user.company_id) {
          const ownCompany = await getCompany(user.company_id);
          setCompanies([ownCompany]);
          setSelectedCompany(ownCompany);
          await loadContactsForCompany(ownCompany.id);
        } else {
          const res = await listCompanies({
            q: searchText || undefined,
            limit: 100,
          });
          setCompanies(res.items);
          const nextSelected =
            res.items.find((c) => c.id === selectedCompany?.id) ??
            res.items[0] ??
            null;
          setSelectedCompany(nextSelected);
          if (nextSelected) {
            await loadContactsForCompany(nextSelected.id);
          } else {
            setContacts([]);
          }
        }
      } catch (err) {
        setError(extractApiError(err, "Failed to load companies.").message);
      } finally {
        setLoading(false);
      }
    },
    [isCustomer, loadContactsForCompany, selectedCompany?.id, user]
  );

  useEffect(() => {
    void loadCompanies();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  const handleSelectCompany = async (company: Company) => {
    setSelectedCompany(company);
    setCompanyFormMode(null);
    setContactFormMode(null);
    setBanner(null);
    await loadContactsForCompany(company.id);
  };

  const handleSelectContact = async (contact: Contact) => {
    setSelectedContact(contact);
    setHistoryLoading(true);
    setError(null);
    try {
      const res = await getContactTickets(contact.id);
      setContactHistory(res.tickets);
    } catch (err) {
      setError(
        extractApiError(err, "Failed to load contact ticket history.").message
      );
    } finally {
      setHistoryLoading(false);
    }
  };

  const openCreateCompany = () => {
    setCompanyFormMode("create");
    setCompanyName("");
    setCompanyDomain("");
    setCompanyIndustry("");
    setCompanyPlan("standard");
    setCompanyActive(true);
  };

  const openEditCompany = () => {
    if (!selectedCompany) return;
    setCompanyFormMode("edit");
    setCompanyName(selectedCompany.name);
    setCompanyDomain(selectedCompany.domain ?? "");
    setCompanyIndustry(selectedCompany.industry ?? "");
    setCompanyPlan(selectedCompany.plan_tier);
    setCompanyActive(selectedCompany.is_active);
  };

  const handleCompanySubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSavingCompany(true);
    setError(null);
    setBanner(null);
    try {
      if (companyFormMode === "create") {
        const created = await createCompany({
          name: companyName.trim(),
          domain: companyDomain.trim() || null,
          industry: companyIndustry.trim() || null,
          plan_tier: companyPlan,
          is_active: companyActive,
        });
        setCompanies((prev) => [created, ...prev]);
        setSelectedCompany(created);
        setContacts([]);
        setBanner(`Company "${created.name}" created.`);
      } else if (companyFormMode === "edit" && selectedCompany) {
        const updated = await updateCompany(selectedCompany.id, {
          name: companyName.trim(),
          domain: companyDomain.trim() || null,
          industry: companyIndustry.trim() || null,
          plan_tier: companyPlan,
          is_active: companyActive,
        });
        setCompanies((prev) =>
          prev.map((c) => (c.id === updated.id ? updated : c))
        );
        setSelectedCompany(updated);
        setBanner(`Company "${updated.name}" updated.`);
      }
      setCompanyFormMode(null);
    } catch (err) {
      setError(extractApiError(err, "Failed to save company.").message);
    } finally {
      setSavingCompany(false);
    }
  };

  const openCreateContact = () => {
    setContactFormMode("create");
    setEditingContactId(null);
    setContactName("");
    setContactEmail("");
    setContactPhone("");
    setContactTitle("");
    setContactActive(true);
  };

  const openEditContact = (contact: Contact) => {
    setContactFormMode("edit");
    setEditingContactId(contact.id);
    setContactName(contact.full_name);
    setContactEmail(contact.email);
    setContactPhone(contact.phone ?? "");
    setContactTitle(contact.job_title ?? "");
    setContactActive(contact.is_active);
  };

  const handleContactSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedCompany) return;
    setSavingContact(true);
    setError(null);
    setBanner(null);
    try {
      if (contactFormMode === "create") {
        const created = await createContact({
          company_id: selectedCompany.id,
          full_name: contactName.trim(),
          email: contactEmail.trim(),
          phone: contactPhone.trim() || null,
          job_title: contactTitle.trim() || null,
        });
        setContacts((prev) => [...prev, created]);
        setBanner(`Contact "${created.full_name}" added.`);
      } else if (contactFormMode === "edit" && editingContactId) {
        const updated = await updateContact(editingContactId, {
          full_name: contactName.trim(),
          email: contactEmail.trim(),
          phone: contactPhone.trim() || null,
          job_title: contactTitle.trim() || null,
          is_active: contactActive,
        });
        setContacts((prev) =>
          prev.map((c) => (c.id === updated.id ? updated : c))
        );
        if (selectedContact?.id === updated.id) {
          setSelectedContact(updated);
        }
        setBanner(`Contact "${updated.full_name}" updated.`);
      }
      setContactFormMode(null);
    } catch (err) {
      setError(extractApiError(err, "Failed to save contact.").message);
    } finally {
      setSavingContact(false);
    }
  };

  if (!user) return null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            {isCustomer ? "My Company & Contacts" : "Companies & Contacts"}
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            {isCustomer
              ? "View your company details, registered contacts, and each contact's ticket history."
              : "Manage customer organizations, contacts, and contact-level ticket history."}
          </p>
        </div>

        {isAdmin && (
          <button
            type="button"
            onClick={openCreateCompany}
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>New Company</span>
          </button>
        )}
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

      {/* Admin Create / Edit Company Form */}
      {isAdmin && companyFormMode && (
        <form
          onSubmit={handleCompanySubmit}
          className="rounded-xl border border-blue-200 bg-white p-5 shadow-sm space-y-4"
        >
          <h2 className="text-base font-semibold text-slate-900">
            {companyFormMode === "create" ? "Create Company" : "Edit Company"}
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div>
              <label
                htmlFor="company-name"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Company Name
              </label>
              <input
                id="company-name"
                type="text"
                required
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label
                htmlFor="company-domain"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Domain
              </label>
              <input
                id="company-domain"
                type="text"
                value={companyDomain}
                onChange={(e) => setCompanyDomain(e.target.value)}
                placeholder="acme.example.com"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label
                htmlFor="company-industry"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Industry
              </label>
              <input
                id="company-industry"
                type="text"
                value={companyIndustry}
                onChange={(e) => setCompanyIndustry(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label
                htmlFor="company-plan"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Plan Tier
              </label>
              <select
                id="company-plan"
                value={companyPlan}
                onChange={(e) => setCompanyPlan(e.target.value as PlanTier)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="standard">Standard</option>
                <option value="growth">Growth</option>
                <option value="enterprise">Enterprise</option>
              </select>
            </div>
          </div>
          <div className="flex items-center justify-between">
            <label className="inline-flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={companyActive}
                onChange={(e) => setCompanyActive(e.target.checked)}
                className="rounded border-slate-300"
              />
              <span>Company active</span>
            </label>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setCompanyFormMode(null)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingCompany}
                className="rounded-lg bg-blue-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
              >
                {savingCompany ? "Saving..." : "Save Company"}
              </button>
            </div>
          </div>
        </form>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading directory...
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Left column: Companies */}
          <section className="lg:col-span-4 rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden flex flex-col">
            <div className="p-4 border-b border-slate-200 space-y-3">
              <div className="flex items-center gap-2 text-slate-900 font-semibold">
                <Building2 className="h-4 w-4 text-blue-600" aria-hidden="true" />
                <h2>Companies ({companies.length})</h2>
              </div>
              {isStaff && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void loadCompanies(companyQuery.trim());
                  }}
                  className="flex gap-2"
                >
                  <div className="relative flex-1">
                    <Search
                      className="h-4 w-4 text-slate-400 absolute left-3 top-2.5"
                      aria-hidden="true"
                    />
                    <input
                      type="search"
                      aria-label="Search companies"
                      value={companyQuery}
                      onChange={(e) => setCompanyQuery(e.target.value)}
                      placeholder="Filter companies..."
                      className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-1.5 text-sm"
                    />
                  </div>
                  <button
                    type="submit"
                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Search
                  </button>
                </form>
              )}
            </div>

            <ul className="divide-y divide-slate-100 max-h-[32rem] overflow-y-auto">
              {companies.length === 0 ? (
                <li className="p-6 text-sm text-slate-500 text-center">
                  No companies found.
                </li>
              ) : (
                companies.map((company) => {
                  const selected = selectedCompany?.id === company.id;
                  return (
                    <li key={company.id}>
                      <button
                        type="button"
                        onClick={() => void handleSelectCompany(company)}
                        className={`w-full text-left px-4 py-3 transition-colors ${
                          selected
                            ? "bg-blue-50 border-l-4 border-l-blue-600"
                            : "hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-sm text-slate-900">
                            {company.name}
                          </span>
                          <span className="text-[11px] uppercase font-medium px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                            {company.plan_tier}
                          </span>
                        </div>
                        <p className="text-xs text-slate-500 mt-0.5">
                          {company.domain || "No domain"} •{" "}
                          {company.is_active ? "Active" : "Inactive"}
                        </p>
                      </button>
                    </li>
                  );
                })
              )}
            </ul>
          </section>

          {/* Right column: Selected Company + Contacts + Contact Ticket History */}
          <div className="lg:col-span-8 space-y-6">
            {selectedCompany ? (
              <>
                <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <h2 className="text-lg font-bold text-slate-900">
                        {selectedCompany.name}
                      </h2>
                      <p className="text-xs text-slate-500 mt-1">
                        Domain: {selectedCompany.domain || "—"} • Industry:{" "}
                        {selectedCompany.industry || "—"} • Plan:{" "}
                        <span className="uppercase font-medium">
                          {selectedCompany.plan_tier}
                        </span>
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {isAdmin && (
                        <button
                          type="button"
                          onClick={openEditCompany}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Edit Company</span>
                        </button>
                      )}
                      {isStaff && (
                        <button
                          type="button"
                          onClick={openCreateContact}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
                        >
                          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Add Contact</span>
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Staff Contact Create / Edit Form */}
                  {isStaff && contactFormMode && (
                    <form
                      onSubmit={handleContactSubmit}
                      className="mt-4 rounded-lg border border-blue-200 bg-blue-50/40 p-4 space-y-3"
                    >
                      <h3 className="text-sm font-semibold text-slate-900">
                        {contactFormMode === "create"
                          ? "Add Contact"
                          : "Edit Contact"}
                      </h3>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <div>
                          <label
                            htmlFor="contact-name"
                            className="block text-xs font-medium text-slate-700 mb-1"
                          >
                            Full Name
                          </label>
                          <input
                            id="contact-name"
                            type="text"
                            required
                            value={contactName}
                            onChange={(e) => setContactName(e.target.value)}
                            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
                          />
                        </div>
                        <div>
                          <label
                            htmlFor="contact-email"
                            className="block text-xs font-medium text-slate-700 mb-1"
                          >
                            Email
                          </label>
                          <input
                            id="contact-email"
                            type="email"
                            required
                            value={contactEmail}
                            onChange={(e) => setContactEmail(e.target.value)}
                            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
                          />
                        </div>
                        <div>
                          <label
                            htmlFor="contact-phone"
                            className="block text-xs font-medium text-slate-700 mb-1"
                          >
                            Phone
                          </label>
                          <input
                            id="contact-phone"
                            type="text"
                            value={contactPhone}
                            onChange={(e) => setContactPhone(e.target.value)}
                            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
                          />
                        </div>
                        <div>
                          <label
                            htmlFor="contact-title"
                            className="block text-xs font-medium text-slate-700 mb-1"
                          >
                            Job Title
                          </label>
                          <input
                            id="contact-title"
                            type="text"
                            value={contactTitle}
                            onChange={(e) => setContactTitle(e.target.value)}
                            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
                          />
                        </div>
                      </div>
                      <div className="flex items-center justify-between">
                        {contactFormMode === "edit" ? (
                          <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                            <input
                              type="checkbox"
                              checked={contactActive}
                              onChange={(e) =>
                                setContactActive(e.target.checked)
                              }
                            />
                            <span>Contact active</span>
                          </label>
                        ) : (
                          <span />
                        )}
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => setContactFormMode(null)}
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
                          >
                            Cancel
                          </button>
                          <button
                            type="submit"
                            disabled={savingContact}
                            className="rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                          >
                            {savingContact ? "Saving..." : "Save Contact"}
                          </button>
                        </div>
                      </div>
                    </form>
                  )}

                  {/* Contacts Table */}
                  <div className="mt-5">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-800 mb-3">
                      <Users className="h-4 w-4 text-slate-500" aria-hidden="true" />
                      <h3>Contacts ({contacts.length})</h3>
                    </div>
                    {contacts.length === 0 ? (
                      <p className="text-sm text-slate-500">
                        No contacts registered for this company.
                      </p>
                    ) : (
                      <div className="overflow-x-auto rounded-lg border border-slate-200">
                        <table className="min-w-full divide-y divide-slate-200 text-sm text-left">
                          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                            <tr>
                              <th className="px-3 py-2.5">Name</th>
                              <th className="px-3 py-2.5">Email</th>
                              <th className="px-3 py-2.5">Job Title</th>
                              <th className="px-3 py-2.5">Actions</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {contacts.map((contact) => (
                              <tr
                                key={contact.id}
                                className={
                                  selectedContact?.id === contact.id
                                    ? "bg-blue-50/70"
                                    : ""
                                }
                              >
                                <td className="px-3 py-2.5 font-medium text-slate-900">
                                  {contact.full_name}
                                  {!contact.is_active && (
                                    <span className="ml-2 text-xs text-slate-400">
                                      (Inactive)
                                    </span>
                                  )}
                                </td>
                                <td className="px-3 py-2.5 text-slate-600">
                                  {contact.email}
                                </td>
                                <td className="px-3 py-2.5 text-slate-600">
                                  {contact.job_title || "—"}
                                </td>
                                <td className="px-3 py-2.5 flex items-center gap-2">
                                  <button
                                    type="button"
                                    onClick={() =>
                                      void handleSelectContact(contact)
                                    }
                                    className="text-xs font-medium text-blue-600 hover:underline"
                                  >
                                    Ticket History
                                  </button>
                                  {isStaff && (
                                    <button
                                      type="button"
                                      onClick={() => openEditContact(contact)}
                                      className="text-xs font-medium text-slate-600 hover:underline"
                                    >
                                      Edit
                                    </button>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                </section>

                {/* Contact Ticket History */}
                {selectedContact && (
                  <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                    <h3 className="text-base font-semibold text-slate-900 mb-3">
                      Ticket History — {selectedContact.full_name}
                    </h3>
                    {historyLoading ? (
                      <p className="text-sm text-slate-500">
                        Loading ticket history...
                      </p>
                    ) : contactHistory.length === 0 ? (
                      <p className="text-sm text-slate-500">
                        This contact has no tickets yet.
                      </p>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="min-w-full divide-y divide-slate-200 text-sm text-left">
                          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                            <tr>
                              <th className="px-3 py-2">Ticket</th>
                              <th className="px-3 py-2">Status</th>
                              <th className="px-3 py-2">Priority</th>
                              <th className="px-3 py-2">Created</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {contactHistory.map((item) => (
                              <tr key={item.id}>
                                <td className="px-3 py-2.5">
                                  <Link
                                    to={`/tickets/${item.id}`}
                                    className="font-semibold text-blue-700 hover:underline"
                                  >
                                    {item.ticket_number}
                                  </Link>
                                  <p className="text-xs text-slate-700">
                                    {item.title}
                                  </p>
                                </td>
                                <td className="px-3 py-2.5">
                                  <TicketStatusBadge status={item.status} />
                                </td>
                                <td className="px-3 py-2.5">
                                  <PriorityBadge priority={item.priority} />
                                </td>
                                <td className="px-3 py-2.5 text-xs text-slate-500">
                                  {new Date(item.created_at).toLocaleString()}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>
                )}
              </>
            ) : (
              <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                Select a company to inspect contacts.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
