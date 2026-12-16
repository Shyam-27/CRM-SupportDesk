import { useState, type ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import {
  Activity,
  Building2,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  Menu,
  PlusCircle,
  ShieldAlert,
  ShieldCheck,
  Ticket,
  Users,
  X,
} from "lucide-react";
import { NotificationBell } from "../components/NotificationBell";
import { useAuth } from "../context/AuthContext";
import type { UserRole } from "../types/auth";

interface AppShellProps {
  children: ReactNode;
}

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  roles: UserRole[];
}

const NAV_ITEMS: NavItem[] = [
  {
    to: "/dashboard",
    label: "Dashboard",
    icon: LayoutDashboard,
    roles: ["customer", "agent", "team_lead", "admin"],
  },
  {
    to: "/tickets",
    label: "Tickets",
    icon: Ticket,
    roles: ["customer", "agent", "team_lead", "admin"],
  },
  {
    to: "/tickets/new",
    label: "Raise Ticket",
    icon: PlusCircle,
    roles: ["customer", "agent", "team_lead", "admin"],
  },
  {
    to: "/sla-breaches",
    label: "SLA Breaches",
    icon: ShieldAlert,
    roles: ["team_lead", "admin"],
  },
  {
    to: "/companies",
    label: "Companies & Contacts",
    icon: Building2,
    roles: ["customer", "agent", "team_lead", "admin"],
  },
  {
    to: "/admin/users",
    label: "Users",
    icon: Users,
    roles: ["admin"],
  },
  {
    to: "/admin/sla",
    label: "SLA Policies",
    icon: ShieldCheck,
    roles: ["admin"],
  },
  {
    to: "/system",
    label: "System Health",
    icon: Activity,
    roles: ["admin"],
  },
];

const ROLE_LABELS: Record<UserRole, string> = {
  customer: "Customer",
  agent: "Support Agent",
  team_lead: "Team Lead",
  admin: "Admin",
};

export function AppShell({ children }: AppShellProps) {
  const { user, logout, setAvailability } = useAuth();
  const navigate = useNavigate();
  const [togglingAvail, setTogglingAvail] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  const visibleNav = user
    ? NAV_ITEMS.filter((item) => item.roles.includes(user.role))
    : [];

  const handleLogout = async () => {
    setSigningOut(true);
    try {
      await logout();
    } finally {
      navigate("/login", { replace: true, state: null });
    }
  };

  const handleToggleAvailability = async () => {
    if (!user) return;
    setTogglingAvail(true);
    try {
      await setAvailability(!user.is_available);
    } finally {
      setTogglingAvail(false);
    }
  };

  return (
    <div className="min-h-[100dvh] flex flex-col md:flex-row bg-slate-50 text-slate-900">
      <aside className="w-full md:w-64 bg-white border-b md:border-b-0 md:border-r border-slate-200 flex-shrink-0 flex flex-col">
        <div className="h-16 px-4 sm:px-5 flex items-center justify-between gap-2.5 border-b border-slate-200">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white shrink-0">
              <LifeBuoy className="h-5 w-5" aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <p className="text-sm font-semibold text-slate-900 leading-tight truncate">
                SupportDesk CRM
              </p>
              <p className="text-xs text-slate-500 truncate">Nectar Assessment</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setMobileMenuOpen((open) => !open)}
            aria-expanded={mobileMenuOpen}
            aria-controls="primary-sidebar-nav"
            aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
            className="md:hidden inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50"
          >
            {mobileMenuOpen ? (
              <X className="h-5 w-5" aria-hidden="true" />
            ) : (
              <Menu className="h-5 w-5" aria-hidden="true" />
            )}
          </button>
        </div>

        <div
          id="primary-sidebar-nav"
          className={`${mobileMenuOpen ? "flex" : "hidden"} md:flex flex-col flex-1`}
        >
          <nav aria-label="Primary" className="p-3 flex-1">
            <ul className="space-y-1">
              {visibleNav.map((item) => {
                const Icon = item.icon;
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      end={item.to === "/dashboard" || item.to === "/tickets"}
                      onClick={() => setMobileMenuOpen(false)}
                      className={({ isActive }) =>
                        `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                          isActive
                            ? "bg-blue-50 text-blue-700 border border-blue-200"
                            : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                        }`
                      }
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>{item.label}</span>
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </nav>

          {user && (user.role === "agent" || user.role === "team_lead") && (
            <div className="p-4 border-t border-slate-200">
              <p className="text-xs font-medium text-slate-500 mb-2">
                Round-Robin Availability
              </p>
              <button
                type="button"
                disabled={togglingAvail}
                onClick={() => void handleToggleAvailability()}
                className={`w-full rounded-lg border px-3 py-2 text-xs font-semibold transition-colors ${
                  user.is_available
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100"
                    : "border-slate-300 bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                {togglingAvail
                  ? "Updating..."
                  : user.is_available
                  ? "Available for Assignment"
                  : "Unavailable (Paused)"}
              </button>
            </div>
          )}
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 bg-white border-b border-slate-200 px-4 sm:px-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            {user && (
              <span className="inline-flex items-center rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700 border border-blue-200">
                {ROLE_LABELS[user.role]}
              </span>
            )}
          </div>

          {user && (
            <div className="flex items-center gap-3">
              <NotificationBell />
              <div className="hidden sm:block text-right">
                <p className="text-sm font-semibold text-slate-900 leading-tight">
                  {user.full_name}
                </p>
                <p className="text-xs text-slate-500">{user.email}</p>
              </div>
              <button
                type="button"
                onClick={() => void handleLogout()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Sign Out</span>
              </button>
            </div>
          )}
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-6xl w-full mx-auto">
          {signingOut ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Signing out...
            </div>
          ) : (
            children
          )}
        </main>
      </div>
    </div>
  );
}
