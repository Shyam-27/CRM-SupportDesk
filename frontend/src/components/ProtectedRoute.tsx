import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { ShieldAlert } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import type { UserRole } from "../types/auth";

interface ProtectedRouteProps {
  allowedRoles?: UserRole[];
  children: ReactNode;
}

export function ProtectedRoute({ allowedRoles, children }: ProtectedRouteProps) {
  const { user, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="rounded-xl bg-white border border-slate-200 p-6 text-sm text-slate-600">
        Verifying session...
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return (
      <div
        role="alert"
        className="rounded-xl bg-white border border-rose-200 p-6 shadow-sm flex items-start gap-3"
      >
        <ShieldAlert className="h-5 w-5 text-rose-600 shrink-0 mt-0.5" aria-hidden="true" />
        <div>
          <h1 className="text-lg font-semibold text-slate-900">Access Restricted</h1>
          <p className="text-sm text-slate-600 mt-1">
            Your current role (<code>{user.role}</code>) does not permit viewing this
            section. Backend authorization remains authoritative for all API requests.
          </p>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
