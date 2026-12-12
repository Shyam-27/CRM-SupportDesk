import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import * as api from "../services/api";

describe("Day 1 Frontend Shell", () => {
  it("renders system health status fetched from backend", async () => {
    vi.spyOn(api, "fetchHealth").mockResolvedValue({
      status: "ok",
      service: "SupportDesk CRM",
      environment: "test",
      checks: {
        database: "ok",
        redis: "ok",
      },
    });

    render(<App />);

    expect(
      screen.getByRole("heading", { name: /System Health & Foundation/i })
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getAllByText("Healthy")).toHaveLength(3);
    });
  });
});
