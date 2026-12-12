export type UserRole = "customer" | "agent" | "team_lead" | "admin";

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  company_id: string | null;
  contact_id: string | null;
  is_active: boolean;
  is_available: boolean;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: UserProfile;
}

export interface LoginPayload {
  email: string;
  password: string;
}
