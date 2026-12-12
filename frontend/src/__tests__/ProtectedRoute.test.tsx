import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ProtectedRoute } from "../components/ProtectedRoute";
import { AuthProvider } from "../context/AuthContext";
import { getAccessToken, setAccessToken } from "../services/api";
import type { UserProfile } from "../types/auth";

const customerUser: UserProfile = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "alice.mercer@acme.example.com",
  full_name: "Alice Mercer",
  role: "customer",
  company_id: "22222222-2222-2222-2222-222222222222",
  contact_id: null,
  is_active: true,
  is_available: true,
  created_at: "2026-12-12T00:00:00Z",
};

const adminUser: UserProfile = {
  ...customerUser,
  id: "33333333-3333-3333-3333-333333333333",
  email: "admin@supportdesk.local",
  full_name: "Morgan Vance",
  role: "admin",
  company_id: null,
};

describe("ProtectedRoute and in-memory token storage", () => {
  it("redirects unauthenticated user to /login", () => {
    render(
      <AuthProvider initialUser={null} skipInitialRefresh>
        <MemoryRouter initialEntries={["/admin"]}>
          <Routes>
            <Route path="/login" element={<div>Login View</div>} />
            <Route
              path="/admin"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <div>Admin Secret Panel</div>
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByText("Login View")).toBeInTheDocument();
  });

  it("blocks customer from admin-only route", () => {
    render(
      <AuthProvider initialUser={customerUser} skipInitialRefresh>
        <MemoryRouter initialEntries={["/admin"]}>
          <Routes>
            <Route
              path="/admin"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <div>Admin Secret Panel</div>
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByText("Access Restricted")).toBeInTheDocument();
  });

  it("grants admin access to admin-only route", () => {
    render(
      <AuthProvider initialUser={adminUser} skipInitialRefresh>
        <MemoryRouter initialEntries={["/admin"]}>
          <Routes>
            <Route
              path="/admin"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <div>Admin Secret Panel</div>
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByText("Admin Secret Panel")).toBeInTheDocument();
  });

  it("keeps access token strictly in memory and never in browser storage", () => {
    setAccessToken("in-memory-jwt-sample");
    expect(getAccessToken()).toBe("in-memory-jwt-sample");
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    setAccessToken(null);
  });
});
