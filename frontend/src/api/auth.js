import { apiRequest } from "./client";

/**
 * Register a new user account.
 * POST /api/auth/signup
 */
export function signup(payload) {
  return apiRequest("/api/auth/signup", {
    method: "POST",
    body: payload,
    skipUnauthorizedHandler: true,
  });
}

/**
 * Authenticate with email and password.
 * POST /api/auth/login
 */
export function login(payload) {
  return apiRequest("/api/auth/login", {
    method: "POST",
    body: payload,
    skipUnauthorizedHandler: true,
  });
}

/**
 * Retrieve the authenticated user's profile.
 * GET /api/auth/me
 */
export function getMe(token) {
  return apiRequest("/api/auth/me", {
    method: "GET",
    token,
  });
}

/**
 * Retrieve own user profile.
 * GET /api/users/me
 */
export function getUserProfile() {
  return apiRequest("/api/users/me", { method: "GET" });
}

/**
 * Update allowlisted user profile fields.
 * PATCH /api/users/me
 */
export function updateUserProfile(updates) {
  return apiRequest("/api/users/me", {
    method: "PATCH",
    body: updates,
  });
}
