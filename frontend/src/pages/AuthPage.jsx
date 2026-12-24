import { useState } from "react";
import { Sparkles, ShieldCheck, Utensils } from "lucide-react";
import LoginForm from "../components/auth/LoginForm";
import SignupForm from "../components/auth/SignupForm";

export default function AuthPage() {
  const [mode, setMode] = useState("login");

  return (
    <div className="auth-layout">
      <section className="auth-hero" aria-label="Twiggy Genie overview">
        <div className="brand-mark">
          <Utensils size={24} aria-hidden="true" />
          <span>Twiggy Genie</span>
        </div>
        <h1>Smart food discovery &amp; ordering, guarded by real rules.</h1>
        <p className="auth-hero-copy">
          Chat with Genie to search restaurants, filter menus by diet and allergens,
          preview delivery ETAs, and confirm orders safely.
        </p>

        <ul className="auth-highlights">
          <li>
            <Sparkles size={18} aria-hidden="true" />
            <span>MCP-powered restaurant discovery &amp; cart management</span>
          </li>
          <li>
            <ShieldCheck size={18} aria-hidden="true" />
            <span>Backend-enforced diet, allergen &amp; order confirmation guardrails</span>
          </li>
        </ul>
      </section>

      <main className="auth-card-container">
        <div className="auth-card">
          <div className="auth-card-header">
            <h2>{mode === "login" ? "Welcome back" : "Create your account"}</h2>
            <p>
              {mode === "login"
                ? "Sign in to access your Twiggy Genie workspace."
                : "Set your city, dietary preferences, and allergens."}
            </p>
          </div>

          {mode === "login" ? (
            <LoginForm onSwitchToSignup={() => setMode("signup")} />
          ) : (
            <SignupForm onSwitchToLogin={() => setMode("login")} />
          )}
        </div>
      </main>
    </div>
  );
}
