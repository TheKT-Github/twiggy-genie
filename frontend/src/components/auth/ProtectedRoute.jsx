import { useAuth } from "../../context/AuthContext";

export default function ProtectedRoute({ children, fallback }) {
  const { isAuthenticated, initializing } = useAuth();

  if (initializing) {
    return (
      <div className="auth-loading-screen" role="status" aria-live="polite">
        <div className="spinner" aria-hidden="true" />
        <p>Verifying your session...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return fallback;
  }

  return children;
}
