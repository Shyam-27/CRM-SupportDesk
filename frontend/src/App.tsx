import { BrowserRouter, Route, Routes } from "react-router-dom";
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

export function App() {
  return (
    <BrowserRouter>
      <AppShell>
        <Routes>
          <Route path="/" element={<FoundationStatusPage />} />
          <Route
            path="/tickets"
            element={<PlannedModulePage title="Tickets Workspace" day="Day 3" />}
          />
          <Route
            path="/companies"
            element={<PlannedModulePage title="Companies & Contacts" day="Day 2" />}
          />
          <Route
            path="/admin"
            element={<PlannedModulePage title="Admin & SLA Policies" day="Day 4" />}
          />
        </Routes>
      </AppShell>
    </BrowserRouter>
  );
}

export default App;
