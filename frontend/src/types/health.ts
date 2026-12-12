export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  environment: string;
  checks: {
    database: "ok" | "error";
    redis: "ok" | "error";
  };
}
