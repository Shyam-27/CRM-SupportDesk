import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { AuthProvider } from "./context/AuthContext";
import { AppShell } from "./layouts/AppShell";
import { FoundationStatusPage } from "./pages/FoundationStatusPage";

function PlannedModulePage({ title, day }: { title: string; day: string }) {
  return (
    <div className="rounded-xl bg-white border border-slate-200 p-6 shadow-sm">
      <h1 className="text-xl font-bold text-slate-900">{title}</h1>
      <p className="text-sm text-slate-600 mt-2">
        Scheduled for {day} according to the approved implementation roadmap.
      </p>
    </div>
  );
}

function LoginPlaceholderPage() {
  return (
    <div className="rounded-xl bg-white border border-slate-200 p-6 shadow-sm max-w-md">
      <h1 className="text-xl font-bold text-slate-900">Sign In</h1>
      <p className="text-sm text-slate-600 mt-2">
        Full role-based login UI and dashboards are scheduled for Day 5.
      </p>
    </div>
  );
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppShell>
          <Routes>
            <Route path="/" element={<FoundationStatusPage />} />
            <Route path="/login" element={<LoginPlaceholderPage />} />
            <Route
              path="/tickets"
              element={
                <ProtectedRoute
                  allowedRoles={["customer", "agent", "team_lead", "admin"]}
                >
                  <PlannedModulePage title="Tickets Workspace" day="Day 3" />
                </ProtectedRoute>
              }
            />
            <Route
              path="/companies"
              element={
                <ProtectedRoute allowedRoles={["agent", "team_lead", "admin"]}>
                  <PlannedModulePage title="Companies & Contacts" day="Day 5" />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <PlannedModulePage title="Admin & SLA Policies" day="Day 5" />
                </ProtectedRoute>
              }
            />
          </Routes>
        </AppShell>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
