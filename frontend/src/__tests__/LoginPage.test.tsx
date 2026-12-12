import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { LoginPage } from "../pages/LoginPage";
import * as api from "../services/api";
import type { AuthTokenResponse } from "../types/auth";

const sampleLoginResponse: AuthTokenResponse = {
  access_token: "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.sample",
  token_type: "bearer",
  expires_in: 900,
  user: {
    id: "11111111-1111-1111-1111-111111111111",
    email: "alice.mercer@acme.example.com",
    full_name: "Alice Mercer",
    role: "customer",
    company_id: "22222222-2222-2222-2222-222222222222",
    contact_id: null,
    is_active: true,
    is_available: false,
    created_at: "2026-12-12T00:00:00Z",
  },
};

describe("LoginPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    api.setAccessToken(null);
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  it("validates blank inputs before calling login API", async () => {
    const postSpy = vi.spyOn(api.apiClient, "post");

    render(
      <AuthProvider initialUser={null} skipInitialRefresh>
        <MemoryRouter initialEntries={["/login"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    expect(
      await screen.findByText(/Please enter a valid email address/i)
    ).toBeInTheDocument();
    expect(postSpy).not.toHaveBeenCalled();
  });

  it("submits credentials, keeps token in memory only, and navigates to dashboard", async () => {
    const postSpy = vi
      .spyOn(api.apiClient, "post")
      .mockResolvedValue({ data: sampleLoginResponse });

    render(
      <AuthProvider initialUser={null} skipInitialRefresh>
        <MemoryRouter initialEntries={["/login"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/dashboard" element={<div>Dashboard Landing</div>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    fireEvent.change(screen.getByLabelText(/Work Email/i), {
      target: { value: "alice.mercer@acme.example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^Password$/i), {
      target: { value: "DemoPassword123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByText("Dashboard Landing")).toBeInTheDocument();
    });

    expect(postSpy).toHaveBeenCalledWith("/auth/login", {
      email: "alice.mercer@acme.example.com",
      password: "DemoPassword123!",
    });
    expect(api.getAccessToken()).toBe(sampleLoginResponse.access_token);
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it("renders backend authentication errors cleanly", async () => {
    vi.spyOn(api.apiClient, "post").mockRejectedValue(
      new Error("Invalid email or password.")
    );

    render(
      <AuthProvider initialUser={null} skipInitialRefresh>
        <MemoryRouter initialEntries={["/login"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    fireEvent.change(screen.getByLabelText(/Work Email/i), {
      target: { value: "wrong@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^Password$/i), {
      target: { value: "wrongpass" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    expect(
      await screen.findByText(/Invalid email or password/i)
    ).toBeInTheDocument();
  });
});
