import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { FoundationStatusPage } from "../pages/FoundationStatusPage";
import * as api from "../services/api";

describe("Application Foundation & Entry Routing", () => {
  it("renders system health status fetched from backend", async () => {
    vi.spyOn(api.apiClient, "get").mockResolvedValue({
      data: {
        status: "ok",
        service: "SupportDesk CRM",
        environment: "test",
        checks: {
          database: "ok",
          redis: "ok",
        },
      },
    });

    render(<FoundationStatusPage />);

    expect(
      screen.getByRole("heading", { name: /System Health & Foundation/i })
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getAllByText("Healthy")).toHaveLength(3);
    });
  });

  it("redirects unauthenticated root visit to the login screen", async () => {
    vi.spyOn(api.apiClient, "post").mockRejectedValue(
      new Error("No refresh cookie")
    );

    render(<App />);

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /Sign in to SupportDesk CRM/i })
      ).toBeInTheDocument();
    });
  });
});
