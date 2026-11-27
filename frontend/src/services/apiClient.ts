import { useAuthStore } from "@/stores/authStore";
import type { AuthResponse, SSEProgressEvent } from "@/types/api";

const RAW_BASE = import.meta.env.VITE_API_BASE_URL || "/api/v1";
export const API_BASE_URL = RAW_BASE.replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;

  constructor(message: string, status: number, code = "API_ERROR", details: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

let inflightRefresh: Promise<AuthResponse | null> | null = null;

export async function refreshAuthSession(): Promise<AuthResponse | null> {
  if (inflightRefresh) return inflightRefresh;

  inflightRefresh = (async () => {
    const csrfCookie = readCookie("aegis_csrf_token") || useAuthStore.getState().csrfToken;
    if (!csrfCookie) {
      return null;
    }
    try {
      const resp = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfCookie,
        },
      });
      if (!resp.ok) {
        return null;
      }
      const data = (await resp.json()) as AuthResponse;
      useAuthStore.getState().setSession({
        accessToken: data.access_token,
        csrfToken: data.csrf_token,
        user: data.user,
        defaultWorkspaceId: data.default_workspace_id,
      });
      return data;
    } catch {
      return null;
    } finally {
      inflightRefresh = null;
    }
  })();

  return inflightRefresh;
}

function buildUrl(path: string, params?: Record<string, unknown>): string {
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const full = `${API_BASE_URL}${cleanPath}`;
  if (!params) return full;

  const sp = new URLSearchParams();
  for (const [key, val] of Object.entries(params)) {
    if (val === undefined || val === null || val === "") continue;
    if (Array.isArray(val)) {
      for (const item of val) {
        if (item !== undefined && item !== null && item !== "") {
          sp.append(key, String(item));
        }
      }
    } else {
      sp.set(key, String(val));
    }
  }
  const qs = sp.toString();
  return qs ? `${full}?${qs}` : full;
}

async function parseErrorResponse(resp: Response): Promise<ApiError> {
  let message = `Error HTTP ${resp.status}`;
  let code = `HTTP_${resp.status}`;
  let details: unknown = null;

  try {
    const body = await resp.json();
    if (body?.error) {
      message = body.error.message || message;
      code = body.error.code || code;
      details = body.error.details ?? null;
    } else if (typeof body?.detail === "string") {
      message = body.detail;
    } else if (Array.isArray(body?.detail)) {
      message = body.detail
        .map((d: { loc?: string[]; msg?: string }) => `${d.loc?.slice(-1)[0] ?? "campo"}: ${d.msg ?? "inválido"}`)
        .join("; ");
      details = body.detail;
    }
  } catch {
    // Non-JSON error body
  }
  return new ApiError(message, resp.status, code, details);
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  params?: Record<string, unknown>;
  skipAuth?: boolean;
  signal?: AbortSignal;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, params, skipAuth = false, signal } = options;
  const url = buildUrl(path, params);

  const exec = async (token: string | null) => {
    const headers: Record<string, string> = {};
    if (body !== undefined && !(body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
    }
    if (!skipAuth && token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    const csrf = readCookie("aegis_csrf_token") || useAuthStore.getState().csrfToken;
    if (csrf && method !== "GET" && method !== "HEAD") {
      headers["X-CSRF-Token"] = csrf;
    }
    return fetch(url, {
      method,
      credentials: "include",
      headers,
      body:
        body === undefined
          ? undefined
          : body instanceof FormData
            ? body
            : JSON.stringify(body),
      signal,
    });
  };

  let resp = await exec(useAuthStore.getState().accessToken);

  if (resp.status === 401 && !skipAuth && !path.startsWith("/auth/")) {
    const refreshed = await refreshAuthSession();
    if (refreshed?.access_token) {
      resp = await exec(refreshed.access_token);
    } else {
      useAuthStore.getState().clearSession();
    }
  }

  if (!resp.ok) {
    throw await parseErrorResponse(resp);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

export async function apiFetchBinary(
  path: string,
  params?: Record<string, unknown>,
  signal?: AbortSignal
): Promise<{ buffer: ArrayBuffer; contentType: string }> {
  const url = buildUrl(path, params);
  const exec = async (token: string | null) =>
    fetch(url, {
      method: "GET",
      credentials: "include",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      signal,
    });

  let resp = await exec(useAuthStore.getState().accessToken);
  if (resp.status === 401) {
    const refreshed = await refreshAuthSession();
    if (refreshed?.access_token) {
      resp = await exec(refreshed.access_token);
    }
  }
  if (!resp.ok) {
    throw await parseErrorResponse(resp);
  }
  const buffer = await resp.arrayBuffer();
  return {
    buffer,
    contentType: resp.headers.get("content-type") || "application/octet-stream",
  };
}

export function apiUploadWithProgress<T>(
  path: string,
  formData: FormData,
  onProgress?: (pct: number) => void
): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", buildUrl(path));
    xhr.withCredentials = true;

    const token = useAuthStore.getState().accessToken;
    if (token) {
      xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    }
    const csrf = readCookie("aegis_csrf_token") || useAuthStore.getState().csrfToken;
    if (csrf) {
      xhr.setRequestHeader("X-CSRF-Token", csrf);
    }

    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && onProgress) {
        onProgress(Math.round((ev.loaded / ev.total) * 100));
      }
    };

    xhr.onload = () => {
      try {
        const parsed = xhr.responseText ? JSON.parse(xhr.responseText) : null;
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(parsed as T);
        } else {
          const msg = parsed?.error?.message || parsed?.detail || `Error HTTP ${xhr.status}`;
          reject(new ApiError(msg, xhr.status, parsed?.error?.code || `HTTP_${xhr.status}`));
        }
      } catch {
        reject(new ApiError(`Error HTTP ${xhr.status}`, xhr.status));
      }
    };

    xhr.onerror = () => reject(new ApiError("Error de red al subir archivos.", 0, "NETWORK_ERROR"));
    xhr.send(formData);
  });
}

/**
 * Consumes authenticated Server-Sent Events (SSE) over fetch ReadableStream
 * so Authorization Bearer tokens never leak into query parameters.
 */
export function subscribeIngestionStream(
  jobId: string,
  onEvent: (event: SSEProgressEvent) => void,
  onError?: (err: Error) => void
): () => void {
  const controller = new AbortController();

  (async () => {
    try {
      const token = useAuthStore.getState().accessToken;
      const resp = await fetch(buildUrl(`/ingestion/${jobId}/stream`), {
        method: "GET",
        credentials: "include",
        headers: {
          Accept: "text/event-stream",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        signal: controller.signal,
      });

      if (!resp.ok || !resp.body) {
        throw new Error(`SSE HTTP ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() ?? "";

        for (const frame of frames) {
          const lines = frame.split("\n");
          for (const line of lines) {
            if (line.startsWith("data:")) {
              const raw = line.slice(5).trim();
              if (!raw) continue;
              try {
                const parsed = JSON.parse(raw) as SSEProgressEvent;
                onEvent(parsed);
              } catch {
                // Ignore malformed partial frame
              }
            }
          }
        }
      }
    } catch (err) {
      if ((err as Error).name !== "AbortError" && onError) {
        onError(err as Error);
      }
    }
  })();

  return () => controller.abort();
}
