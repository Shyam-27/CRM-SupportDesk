import axios, { AxiosError, type InternalAxiosRequestConfig } from "axios";
import type { AuthTokenResponse, LoginPayload, UserProfile } from "../types/auth";
import type { HealthResponse } from "../types/health";

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1";

// Access token lives strictly in JS module memory (never localStorage or sessionStorage).
let inMemoryAccessToken: string | null = null;
let refreshPromise: Promise<AuthTokenResponse> | null = null;

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  withCredentials: true,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.request.use((config) => {
  if (inMemoryAccessToken) {
    config.headers.Authorization = `Bearer ${inMemoryAccessToken}`;
  }
  return config;
});

interface RetryableRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as RetryableRequestConfig | undefined;
    const url = originalRequest?.url ?? "";

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !url.includes("/auth/login") &&
      !url.includes("/auth/refresh") &&
      !url.includes("/auth/logout")
    ) {
      originalRequest._retry = true;
      try {
        const refreshed = await refreshSession();
        setAccessToken(refreshed.access_token);
        originalRequest.headers.Authorization = `Bearer ${refreshed.access_token}`;
        return apiClient(originalRequest);
      } catch {
        setAccessToken(null);
      }
    }

    return Promise.reject(error);
  }
);

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await apiClient.get<HealthResponse>("/health");
  return response.data;
}

export async function loginRequest(payload: LoginPayload): Promise<AuthTokenResponse> {
  const response = await apiClient.post<AuthTokenResponse>("/auth/login", payload);
  setAccessToken(response.data.access_token);
  return response.data;
}

export function refreshSession(): Promise<AuthTokenResponse> {
  if (!refreshPromise) {
    refreshPromise = apiClient
      .post<AuthTokenResponse>("/auth/refresh")
      .then((response) => {
        setAccessToken(response.data.access_token);
        return response.data;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

export async function logoutRequest(): Promise<void> {
  try {
    await apiClient.post("/auth/logout");
  } finally {
    setAccessToken(null);
  }
}

export async function fetchCurrentUser(): Promise<UserProfile> {
  const response = await apiClient.get<UserProfile>("/auth/me");
  return response.data;
}

export function extractApiError(
  error: unknown,
  fallback = "An unexpected error occurred."
): { code?: string; message: string; status?: number; details?: Record<string, unknown> } {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status;
    const data = error.response?.data as
      | { error?: { code?: string; message?: string; details?: unknown } }
      | undefined;
    if (data?.error?.message) {
      return {
        code: data.error.code,
        message: data.error.message,
        status,
        details:
          typeof data.error.details === "object" && data.error.details !== null
            ? (data.error.details as Record<string, unknown>)
            : undefined,
      };
    }
    if (error.message) {
      return { message: error.message, status };
    }
  }
  if (error instanceof Error) {
    return { message: error.message };
  }
  return { message: fallback };
}
