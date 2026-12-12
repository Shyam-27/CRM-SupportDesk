import { apiClient } from "./api";
import type { UserProfile, UserRole } from "../types/auth";
import type {
  Company,
  CompanyListResponse,
  Contact,
  ContactListResponse,
  ContactTicketHistoryResponse,
  PlanTier,
  SLABreachListResponse,
  SLAPolicy,
  TicketSLAStatus,
  UserCreatePayload,
  UserListResponse,
  UserUpdatePayload,
} from "../types/crm";
import type { TicketPriority } from "../types/ticket";

export async function listUsers(params?: {
  role?: UserRole;
  is_active?: boolean;
  is_available?: boolean;
  company_id?: string;
  q?: string;
  skip?: number;
  limit?: number;
}): Promise<UserListResponse> {
  const response = await apiClient.get<UserListResponse>("/users", { params });
  return response.data;
}

export async function createUser(payload: UserCreatePayload): Promise<UserProfile> {
  const response = await apiClient.post<UserProfile>("/users", payload);
  return response.data;
}

export async function updateUser(
  userId: string,
  payload: UserUpdatePayload
): Promise<UserProfile> {
  const response = await apiClient.patch<UserProfile>(`/users/${userId}`, payload);
  return response.data;
}

export async function updateMyAvailability(
  isAvailable: boolean
): Promise<UserProfile> {
  const response = await apiClient.patch<UserProfile>("/users/me/availability", {
    is_available: isAvailable,
  });
  return response.data;
}

export async function listCompanies(params?: {
  is_active?: boolean;
  q?: string;
  skip?: number;
  limit?: number;
}): Promise<CompanyListResponse> {
  const response = await apiClient.get<CompanyListResponse>("/companies", {
    params,
  });
  return response.data;
}

export async function getCompany(companyId: string): Promise<Company> {
  const response = await apiClient.get<Company>(`/companies/${companyId}`);
  return response.data;
}

export async function createCompany(payload: {
  name: string;
  domain?: string | null;
  industry?: string | null;
  plan_tier?: PlanTier;
  is_active?: boolean;
}): Promise<Company> {
  const response = await apiClient.post<Company>("/companies", payload);
  return response.data;
}

export async function updateCompany(
  companyId: string,
  payload: {
    name?: string;
    domain?: string | null;
    industry?: string | null;
    plan_tier?: PlanTier;
    is_active?: boolean;
  }
): Promise<Company> {
  const response = await apiClient.patch<Company>(
    `/companies/${companyId}`,
    payload
  );
  return response.data;
}

export async function listContacts(params?: {
  company_id?: string;
  is_active?: boolean;
  q?: string;
  skip?: number;
  limit?: number;
}): Promise<ContactListResponse> {
  const response = await apiClient.get<ContactListResponse>("/contacts", {
    params,
  });
  return response.data;
}

export async function getContactTickets(
  contactId: string
): Promise<ContactTicketHistoryResponse> {
  const response = await apiClient.get<ContactTicketHistoryResponse>(
    `/contacts/${contactId}/tickets`
  );
  return response.data;
}

export async function createContact(payload: {
  company_id: string;
  full_name: string;
  email: string;
  phone?: string | null;
  job_title?: string | null;
}): Promise<Contact> {
  const response = await apiClient.post<Contact>("/contacts", payload);
  return response.data;
}

export async function updateContact(
  contactId: string,
  payload: {
    full_name?: string;
    email?: string;
    phone?: string | null;
    job_title?: string | null;
    is_active?: boolean;
  }
): Promise<Contact> {
  const response = await apiClient.patch<Contact>(
    `/contacts/${contactId}`,
    payload
  );
  return response.data;
}

export async function listSlaPolicies(): Promise<SLAPolicy[]> {
  const response = await apiClient.get<SLAPolicy[]>("/sla/policies");
  return response.data;
}

export async function updateSlaPolicy(
  priority: TicketPriority,
  payload: {
    name?: string;
    first_response_minutes?: number;
    resolution_minutes?: number;
    is_active?: boolean;
  }
): Promise<SLAPolicy> {
  const response = await apiClient.put<SLAPolicy>(
    `/sla/policies/${priority}`,
    payload
  );
  return response.data;
}

export async function getTicketSla(ticketId: string): Promise<TicketSLAStatus> {
  const response = await apiClient.get<TicketSLAStatus>(
    `/sla/tickets/${ticketId}`
  );
  return response.data;
}

export async function listSlaBreaches(params?: {
  breach_type?: "first_response" | "resolution";
  skip?: number;
  limit?: number;
}): Promise<SLABreachListResponse> {
  const response = await apiClient.get<SLABreachListResponse>("/sla/breaches", {
    params,
  });
  return response.data;
}
