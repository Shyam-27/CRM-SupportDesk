import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Plus, Users } from "lucide-react";
import { extractApiError } from "../services/api";
import {
  createUser,
  listCompanies,
  listUsers,
  updateUser,
} from "../services/crm";
import type { UserProfile, UserRole } from "../types/auth";
import type { Company } from "../types/crm";

export function AdminUsersPage() {
  const [users, setUsers] = useState<UserProfile[]>([]);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [roleFilter, setRoleFilter] = useState<string>("");
  const [searchText, setSearchText] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  // Create user state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("agent");
  const [companyId, setCompanyId] = useState("");
  const [isAvailable, setIsAvailable] = useState(true);
  const [creating, setCreating] = useState(false);

  const [updatingId, setUpdatingId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [userRes, companyRes] = await Promise.all([
        listUsers({
          role: (roleFilter || undefined) as UserRole | undefined,
          q: searchText.trim() || undefined,
          limit: 200,
        }),
        listCompanies({ limit: 200 }),
      ]);
      setUsers(userRes.items);
      setCompanies(companyRes.items);
    } catch (err) {
      setError(extractApiError(err, "Failed to load users.").message);
    } finally {
      setLoading(false);
    }
  }, [roleFilter, searchText]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const companyNameMap = new Map(companies.map((c) => [c.id, c.name]));

  const handleCreateUser = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBanner(null);

    if (role === "customer" && !companyId) {
      setError("A company must be selected when creating a Customer account.");
      return;
    }

    setCreating(true);
    try {
      const created = await createUser({
        email: email.trim(),
        full_name: fullName.trim(),
        password,
        role,
        company_id: role === "customer" ? companyId : null,
        is_active: true,
        is_available: role === "customer" ? false : isAvailable,
      });
      setUsers((prev) => [created, ...prev]);
      setShowCreateForm(false);
      setFullName("");
      setEmail("");
      setPassword("");
      setCompanyId("");
      setBanner(`User "${created.full_name}" (${created.email}) created.`);
    } catch (err) {
      setError(extractApiError(err, "Failed to create user.").message);
    } finally {
      setCreating(false);
    }
  };

  const handleToggleActive = async (target: UserProfile) => {
    setUpdatingId(target.id);
    setError(null);
    setBanner(null);
    try {
      const updated = await updateUser(target.id, {
        is_active: !target.is_active,
      });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setBanner(
        `${updated.full_name} marked as ${updated.is_active ? "active" : "inactive"}.`
      );
    } catch (err) {
      setError(extractApiError(err, "Failed to update user.").message);
    } finally {
      setUpdatingId(null);
    }
  };

  const handleToggleAvailability = async (target: UserProfile) => {
    setUpdatingId(target.id);
    setError(null);
    setBanner(null);
    try {
      const updated = await updateUser(target.id, {
        is_available: !target.is_available,
      });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
    } catch (err) {
      setError(extractApiError(err, "Failed to update availability.").message);
    } finally {
      setUpdatingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            <Users className="h-6 w-6 text-blue-600" aria-hidden="true" />
            <span>User Management</span>
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Administer staff accounts, customer accounts, active status, and
            round-robin availability.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowCreateForm((v) => !v)}
          className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span>{showCreateForm ? "Close Form" : "Create User"}</span>
        </button>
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

      {showCreateForm && (
        <form
          onSubmit={handleCreateUser}
          className="rounded-xl border border-blue-200 bg-white p-5 shadow-sm space-y-4"
        >
          <h2 className="text-base font-semibold text-slate-900">
            Create New User
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <div>
              <label
                htmlFor="user-full-name"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Full Name
              </label>
              <input
                id="user-full-name"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label
                htmlFor="user-email"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Email Address
              </label>
              <input
                id="user-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label
                htmlFor="user-password"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Initial Password (min 8 chars)
              </label>
              <input
                id="user-password"
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label
                htmlFor="user-role"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Role
              </label>
              <select
                id="user-role"
                value={role}
                onChange={(e) => setRole(e.target.value as UserRole)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="agent">Support Agent</option>
                <option value="team_lead">Team Lead</option>
                <option value="admin">Admin</option>
                <option value="customer">Customer</option>
              </select>
            </div>

            {role === "customer" ? (
              <div>
                <label
                  htmlFor="user-company"
                  className="block text-xs font-medium text-slate-700 mb-1"
                >
                  Customer Company
                </label>
                <select
                  id="user-company"
                  required
                  value={companyId}
                  onChange={(e) => setCompanyId(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Select company...</option>
                  {companies.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
            ) : (
              <div className="flex items-end pb-2">
                <label className="inline-flex items-center gap-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={isAvailable}
                    onChange={(e) => setIsAvailable(e.target.checked)}
                  />
                  <span>Available for round-robin assignment</span>
                </label>
              </div>
            )}
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowCreateForm(false)}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={creating}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {creating ? "Creating..." : "Create Account"}
            </button>
          </div>
        </form>
      )}

      {/* Filters */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm flex flex-wrap items-center gap-3">
        <input
          type="search"
          aria-label="Search users"
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
          placeholder="Filter by name or email..."
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm min-w-[220px]"
        />
        <select
          aria-label="Filter by role"
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
        >
          <option value="">All Roles</option>
          <option value="customer">Customer</option>
          <option value="agent">Support Agent</option>
          <option value="team_lead">Team Lead</option>
          <option value="admin">Admin</option>
        </select>
      </div>

      {/* Users table */}
      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading users...
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">User</th>
                <th className="px-4 py-3">Role</th>
                <th className="px-4 py-3">Company</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Availability</th>
                <th className="px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => (
                <tr key={u.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <p className="font-semibold text-slate-900">{u.full_name}</p>
                    <p className="text-xs text-slate-500">{u.email}</p>
                  </td>
                  <td className="px-4 py-3 capitalize font-medium text-slate-700">
                    {u.role.replace("_", " ")}
                  </td>
                  <td className="px-4 py-3 text-slate-600">
                    {u.company_id
                      ? (companyNameMap.get(u.company_id) ?? u.company_id)
                      : "Internal Staff"}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium ${
                        u.is_active
                          ? "bg-emerald-50 text-emerald-700"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {u.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    {u.role === "customer" ? (
                      <span className="text-xs text-slate-400">N/A</span>
                    ) : (
                      <button
                        type="button"
                        disabled={updatingId === u.id}
                        onClick={() => void handleToggleAvailability(u)}
                        className={`rounded-full px-2.5 py-0.5 text-xs font-medium border ${
                          u.is_available
                            ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                            : "border-slate-200 bg-slate-100 text-slate-600"
                        }`}
                      >
                        {u.is_available ? "Available" : "Unavailable"}
                      </button>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <button
                      type="button"
                      disabled={updatingId === u.id}
                      onClick={() => void handleToggleActive(u)}
                      className="text-xs font-medium text-blue-600 hover:underline disabled:opacity-50"
                    >
                      {u.is_active ? "Deactivate" : "Activate"}
                    </button>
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
