import { api, unwrap } from "./api";
import type { ApiEnvelope, TokenPair, User } from "../types";

export interface AuthPayload {
  user: User;
  tokens: TokenPair;
}

export interface RegisterInput {
  email: string;
  password: string;
  full_name: string;
  phone?: string;
}

export const authService = {
  async register(input: RegisterInput): Promise<AuthPayload> {
    return unwrap(api.post<ApiEnvelope<AuthPayload>>("/auth/register", input));
  },
  async login(email: string, password: string): Promise<AuthPayload> {
    return unwrap(api.post<ApiEnvelope<AuthPayload>>("/auth/login", { email, password }));
  },
  async logout(): Promise<void> {
    await api.post("/auth/logout");
  },
  async me(): Promise<User> {
    return unwrap(api.get<ApiEnvelope<User>>("/auth/me"));
  },
  async updateMe(payload: Record<string, unknown>): Promise<User> {
    return unwrap(api.patch<ApiEnvelope<User>>("/auth/me", payload));
  },
};
