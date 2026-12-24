import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { getMe, login as loginApi, signup as signupApi } from "../api/auth";
import {
  clearStoredToken,
  getStoredToken,
  setOnUnauthorized,
  setStoredToken,
} from "../api/client";

/**
 * Security note:
 * Access tokens are stored in `sessionStorage` for tab-scoped persistence across
 * page reloads. `sessionStorage` remains accessible to JavaScript in the page
 * context and is not a substitute for HttpOnly cookies in a hardened production
 * deployment; all untrusted text is rendered via React JSX (never dangerouslySetInnerHTML).
 */
const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => getStoredToken());
  const [user, setUser] = useState(null);
  const [initializing, setInitializing] = useState(() => Boolean(getStoredToken()));

  const logout = useCallback(() => {
    clearStoredToken();
    setToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    setOnUnauthorized(() => {
      logout();
    });
    return () => setOnUnauthorized(null);
  }, [logout]);

  useEffect(() => {
    let active = true;

    async function restoreSession() {
      const savedToken = getStoredToken();
      if (!savedToken) {
        if (active) setInitializing(false);
        return;
      }

      try {
        const profile = await getMe(savedToken);
        if (active) {
          setToken(savedToken);
          setUser(profile);
        }
      } catch {
        clearStoredToken();
        if (active) {
          setToken(null);
          setUser(null);
        }
      } finally {
        if (active) setInitializing(false);
      }
    }

    restoreSession();
    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (credentials) => {
    const response = await loginApi(credentials);
    setStoredToken(response.access_token);
    setToken(response.access_token);
    setUser(response.user);
    return response.user;
  }, []);

  const signup = useCallback(async (payload) => {
    const response = await signupApi(payload);
    setStoredToken(response.access_token);
    setToken(response.access_token);
    setUser(response.user);
    return response.user;
  }, []);

  const updateUser = useCallback((updatedProfile) => {
    if (updatedProfile && typeof updatedProfile === "object") {
      setUser(updatedProfile);
    }
  }, []);

  const value = {
    token,
    user,
    isAuthenticated: Boolean(token && user),
    initializing,
    login,
    signup,
    logout,
    updateUser,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}
