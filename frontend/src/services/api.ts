import axios, { AxiosError, AxiosResponse, InternalAxiosRequestConfig } from "axios";
import type { ApiEnvelope, ApiErrorEnvelope, Paged, Pagination, TokenPair } from "../types";

// The Render API is the production-safe fallback when Vercel has not injected
// VITE_API_BASE_URL at build time. Local development can still override this
// with frontend/.env.
const configuredBase = import.meta.env.VITE_API_BASE_URL ?? "https://sarvya.onrender.com/api/v1";
export const API_BASE_URL = configuredBase.replace(/\/+$/, "");
export const API_ORIGIN = API_BASE_URL.replace(/\/api\/v1$/, "");

const ACCESS_KEY = "pavexa.access_token";
const REFRESH_KEY = "pavexa.refresh_token";

export const tokenStore = {
  get access(): string | null {
    return localStorage.getItem(ACCESS_KEY);
  },
  get refresh(): string | null {
    return localStorage.getItem(REFRESH_KEY);
  },
  set(tokens: TokenPair): void {
    localStorage.setItem(ACCESS_KEY, tokens.access_token);
    if (tokens.refresh_token) localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
  },
  clear(): void {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
  },
};

type RetryableConfig = InternalAxiosRequestConfig & { _retry?: boolean };

let sessionExpiredHandler: (() => void) | null = null;

export function setSessionExpiredHandler(handler: (() => void) | null): void {
  sessionExpiredHandler = handler;
}

export const api = axios.create({ baseURL: API_BASE_URL, timeout: 25000 });

api.interceptors.request.use((config) => {
  const token = tokenStore.access;
  if (token) {
    config.headers = config.headers ?? {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshInFlight: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  const refreshToken = tokenStore.refresh;
  if (!refreshToken) return null;
  try {
    const response = await axios.post<ApiEnvelope<{ tokens: TokenPair }>>(
      `${API_BASE_URL}/auth/refresh`,
      { refresh_token: refreshToken },
      { timeout: 15000 },
    );
    const tokens = response.data.data.tokens;
    tokenStore.set(tokens);
    return tokens.access_token;
  } catch {
    tokenStore.clear();
    return null;
  }
}

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError<ApiErrorEnvelope>) => {
    const original = error.config as RetryableConfig | undefined;
    const status = error.response?.status;
    const url = original?.url ?? "";
    const isAuthCall =
      url.includes("/auth/login") || url.includes("/auth/register") || url.includes("/auth/refresh");

    if (status === 401 && original && !original._retry && !isAuthCall && tokenStore.refresh) {
      original._retry = true;
      if (!refreshInFlight) {
        refreshInFlight = refreshAccessToken().finally(() => {
          refreshInFlight = null;
        });
      }
      const freshToken = await refreshInFlight;
      if (freshToken) {
        original.headers.Authorization = `Bearer ${freshToken}`;
        return api(original);
      }
      sessionExpiredHandler?.();
    }
    return Promise.reject(error);
  },
);

export async function unwrap<T>(request: Promise<AxiosResponse<ApiEnvelope<T>>>): Promise<T> {
  const response = await request;
  return response.data.data;
}

export async function unwrapPaged<T>(request: Promise<AxiosResponse<ApiEnvelope<T[]>>>): Promise<Paged<T>> {
  const response = await request;
  const items = response.data.data ?? [];
  const fallback: Pagination = {
    page: 1,
    per_page: Math.max(items.length, 20),
    total: items.length,
    pages: 1,
  };
  return { items, pagination: response.data.meta?.pagination ?? fallback };
}

export function getApiErrorMessage(error: unknown, fallback = "Something went wrong. Please try again."): string {
  if (axios.isAxiosError(error)) {
    const envelope = error.response?.data as ApiErrorEnvelope | undefined;
    const apiError = envelope?.error;
    if (apiError?.message) {
      const details = apiError.details;
      if (Array.isArray(details) && details.length > 0) {
        const extra = details
          .map((item) => (item.field ? `${item.field}: ${item.message}` : item.message))
          .join(" ");
        return `${apiError.message} ${extra}`;
      }
      return apiError.message;
    }
    if (!error.response) {
      return "Cannot reach the server. Check that the backend is running.";
    }
  }
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export function resolveMediaUrl(url?: string | null): string {
  if (!url) return "";
  if (/^https?:\/\//i.test(url)) return url;
  return `${API_ORIGIN}${url.startsWith("/") ? "" : "/"}${url}`;
}
