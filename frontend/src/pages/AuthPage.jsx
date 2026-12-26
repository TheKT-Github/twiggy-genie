import { useState } from "react";
import { Languages, ShieldCheck, Sparkles, Utensils } from "lucide-react";
import LoginForm from "../components/auth/LoginForm";
import SignupForm from "../components/auth/SignupForm";

const AUTH_GALLERY_ITEMS = [
  { src: "/assets/food/pizza.jpg", label: "Pizza" },
  { src: "/assets/food/burger.jpg", label: "Burgers" },
  { src: "/assets/food/indian.jpg", label: "Indian" },
  { src: "/assets/food/dessert.jpg", label: "Desserts" },
  { src: "/assets/food/snacks.jpg", label: "Snacks" },
];

export default function AuthPage() {
  const [mode, setMode] = useState("login");

  return (
    <div className="auth-layout">
      <section className="auth-hero" aria-label="Twiggy Genie overview">
        <div className="auth-hero-glow" aria-hidden="true" />

        <div className="auth-hero-inner">
          <div className="auth-hero-top">
            <div className="brand-mark auth-brand-mark">
              <Utensils size={22} aria-hidden="true" />
              <span>Twiggy Genie</span>
            </div>

            <div className="auth-lang-pill">
              <Languages size={14} aria-hidden="true" />
              <span>English &amp; Hinglish</span>
            </div>
          </div>

          <h1 className="auth-hero-title">
            Good food.
            <br />
            <span>Better conversations.</span>
          </h1>

          <p className="auth-hero-copy">
            Order what you love, just by telling Genie what you&apos;re craving.
            Discover menus, respect your diet and allergens, and confirm orders safely.
          </p>

          <div className="auth-food-showcase" aria-hidden="true">
            <div className="auth-hero-image-frame">
              <img
                src="/assets/food/biryani.jpg"
                alt=""
                width={640}
                height={640}
                loading="eager"
                decoding="async"
                className="auth-hero-image"
              />
            </div>

            <div className="auth-food-strip">
              {AUTH_GALLERY_ITEMS.map((item) => (
                <div key={item.label} className="auth-food-thumb">
                  <img
                    src={item.src}
                    alt=""
                    width={400}
                    height={400}
                    loading="lazy"
                    decoding="async"
                    className="auth-food-thumb-img"
                  />
                  <span>{item.label}</span>
                </div>
              ))}
            </div>
          </div>

          <ul className="auth-highlights">
            <li>
              <Sparkles size={16} aria-hidden="true" />
              <span>MCP-powered restaurant discovery &amp; cart management</span>
            </li>
            <li>
              <ShieldCheck size={16} aria-hidden="true" />
              <span>Backend-enforced diet, allergen &amp; order confirmation guardrails</span>
            </li>
          </ul>
        </div>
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
