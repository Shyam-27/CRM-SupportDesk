import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { Activity, Building2, LifeBuoy, ShieldCheck, Ticket } from "lucide-react";

interface AppShellProps {
  children: ReactNode;
}

const navItems = [
  { to: "/", label: "System Foundation", icon: Activity },
  { to: "/tickets", label: "Tickets (Day 3)", icon: Ticket },
  { to: "/companies", label: "Companies (Day 2)", icon: Building2 },
  { to: "/admin", label: "Admin & SLA (Day 4)", icon: ShieldCheck },
];

export function AppShell({ children }: AppShellProps) {
  return (
    <div className="min-h-[100dvh] flex flex-col md:flex-row bg-slate-50 text-slate-900">
      <aside className="w-full md:w-64 bg-white border-b md:border-b-0 md:border-r border-slate-200 flex-shrink-0">
        <div className="h-16 px-5 flex items-center gap-2.5 border-b border-slate-200">
          <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white">
            <LifeBuoy className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <p className="text-sm font-semibold text-slate-900 leading-tight">
              SupportDesk CRM
            </p>
            <p className="text-xs text-slate-500">Nectar Assessment</p>
          </div>
        </div>

        <nav aria-label="Primary" className="p-3">
          <ul className="space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.to === "/"}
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
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 bg-white border-b border-slate-200 px-6 flex items-center justify-between">
          <span className="text-sm font-medium text-slate-600">
            Day 1 — Project Foundation &amp; Infrastructure
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1 text-xs font-medium text-blue-700 border border-blue-200">
            Environment Ready
          </span>
        </header>

        <main className="flex-1 p-6 max-w-6xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
