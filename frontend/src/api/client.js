/**
 * Centralized API client for Twiggy Genie.
 * Uses same-origin `/api` in dev (Vite proxy) or `VITE_API_BASE_URL` in production.
 */

const TOKEN_STORAGE_KEY = "twiggy_genie_token";

let onUnauthorizedCallback = null;

export function setOnUnauthorized(handler) {
  onUnauthorizedCallback = typeof handler === "function" ? handler : null;
}

export function triggerUnauthorized() {
  if (onUnauthorizedCallback) {
    onUnauthorizedCallback();
  }
}

export function getStoredToken() {
  try {
    return sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token) {
  try {
    if (token) {
      sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota / privacy mode errors cleanly
  }
}

export function clearStoredToken() {
  setStoredToken(null);
}

export function getApiBaseUrl() {
  const configured = import.meta.env?.VITE_API_BASE_URL;
  if (typeof configured === "string" && configured.trim() !== "") {
    return configured.trim().replace(/\/+$/, "");
  }
  return "";
}

export class ApiError extends Error {
  constructor(message, status = 0, details = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = details;
  }
}

/**
 * Parse FastAPI error payloads, including Pydantic v2 validation lists (`detail: [...]`).
 */
export function parseApiErrorMessage(payload, fallbackMessage) {
  if (!payload || typeof payload !== "object") {
    return fallbackMessage;
  }

  const { detail } = payload;
  if (typeof detail === "string" && detail.trim()) {
    return detail.trim();
  }

  if (Array.isArray(detail) && detail.length > 0) {
    const formatted = detail
      .map((item) => {
        if (typeof item === "string") return item;
        const field = Array.isArray(item.loc)
          ? item.loc.filter((part) => part !== "body").join(".")
          : "";
        const msg = item.msg || "Invalid value";
        return field ? `${field}: ${msg}` : msg;
      })
      .join("; ");
    if (formatted) return formatted;
  }

  return fallbackMessage;
}

export async function apiRequest(path, options = {}) {
  const {
    method = "GET",
    body = undefined,
    token = undefined,
    headers = {},
    signal = undefined,
    skipUnauthorizedHandler = false,
  } = options;

  const authToken = token !== undefined ? token : getStoredToken();
  const requestHeaders = {
    Accept: "application/json",
    ...headers,
  };

  if (body !== undefined) {
    requestHeaders["Content-Type"] = "application/json";
  }

  if (authToken) {
    requestHeaders.Authorization = `Bearer ${authToken}`;
  }

  const url = `${getApiBaseUrl()}${path}`;
  let response;

  try {
    response = await fetch(url, {
      method,
      headers: requestHeaders,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (networkError) {
    if (networkError && networkError.name === "AbortError") {
      throw networkError;
    }
    throw new ApiError(
      "Unable to reach the Twiggy Genie server. Please check your connection.",
      0
    );
  }

  const contentType = response.headers.get("content-type") || "";
  let parsedBody = null;
  if (contentType.includes("application/json")) {
    try {
      parsedBody = await response.json();
    } catch {
      parsedBody = null;
    }
  }

  if (!response.ok) {
    if (response.status === 401 && !skipUnauthorizedHandler && onUnauthorizedCallback) {
      onUnauthorizedCallback();
    }
    const fallback = `Request failed with status ${response.status}.`;
    const message = parseApiErrorMessage(parsedBody, fallback);
    throw new ApiError(message, response.status, parsedBody);
  }

  return parsedBody;
}
