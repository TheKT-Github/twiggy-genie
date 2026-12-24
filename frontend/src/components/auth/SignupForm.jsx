import { useState } from "react";
import { Eye, EyeOff, UserPlus } from "lucide-react";
import { useAuth } from "../../context/AuthContext";

const DIET_OPTIONS = [
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-Vegetarian" },
];

export default function SignupForm({ onSwitchToLogin }) {
  const { signup } = useAuth();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState("veg");
  const [allergensInput, setAllergensInput] = useState("");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [defaultBudget, setDefaultBudget] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");

    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    const trimmedCity = city.trim();

    if (!trimmedName || !trimmedEmail || !password || !trimmedCity) {
      setError("Name, email, password, and city are required.");
      return;
    }

    if (password.length < 8 || password.length > 128) {
      setError("Password must be between 8 and 128 characters.");
      return;
    }

    let parsedBudget = null;
    if (defaultBudget.trim() !== "") {
      parsedBudget = Number(defaultBudget);
      if (!Number.isInteger(parsedBudget) || parsedBudget <= 0) {
        setError("Default budget must be a positive whole number.");
        return;
      }
    }

    const allergens = allergensInput
      .split(",")
      .map((item) => item.trim().toLowerCase())
      .filter(Boolean);

    setSubmitting(true);
    try {
      await signup({
        name: trimmedName,
        email: trimmedEmail,
        password,
        city: trimmedCity,
        diet,
        allergens,
        delivery_address: deliveryAddress.trim(),
        default_budget: parsedBudget,
      });
    } catch (err) {
      setError(err.message || "Could not create account. Please check your details.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="auth-form" onSubmit={handleSubmit} noValidate>
      {error && (
        <div className="alert-error" role="alert">
          {error}
        </div>
      )}

      <div className="form-row-2">
        <div className="form-field">
          <label htmlFor="signup-name">Full Name</label>
          <input
            id="signup-name"
            type="text"
            autoComplete="name"
            required
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Asha Rao"
            disabled={submitting}
          />
        </div>

        <div className="form-field">
          <label htmlFor="signup-city">City</label>
          <input
            id="signup-city"
            type="text"
            required
            maxLength={80}
            value={city}
            onChange={(e) => setCity(e.target.value)}
            placeholder="Bengaluru"
            disabled={submitting}
          />
        </div>
      </div>

      <div className="form-field">
        <label htmlFor="signup-email">Email</label>
        <input
          id="signup-email"
          type="email"
          autoComplete="email"
          required
          maxLength={254}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@example.com"
          disabled={submitting}
        />
      </div>

      <div className="form-field">
        <label htmlFor="signup-password">Password (min 8 characters)</label>
        <div className="password-input-wrap">
          <input
            id="signup-password"
            type={showPassword ? "text" : "password"}
            autoComplete="new-password"
            required
            minLength={8}
            maxLength={128}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="At least 8 characters"
            disabled={submitting}
          />
          <button
            type="button"
            className="password-toggle"
            onClick={() => setShowPassword((prev) => !prev)}
            aria-label={showPassword ? "Hide password" : "Show password"}
          >
            {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
          </button>
        </div>
      </div>

      <div className="form-row-2">
        <div className="form-field">
          <label htmlFor="signup-diet">Dietary Preference</label>
          <select
            id="signup-diet"
            value={diet}
            onChange={(e) => setDiet(e.target.value)}
            disabled={submitting}
          >
            {DIET_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="form-field">
          <label htmlFor="signup-budget">Default Budget (₹, optional)</label>
          <input
            id="signup-budget"
            type="number"
            min="1"
            step="1"
            value={defaultBudget}
            onChange={(e) => setDefaultBudget(e.target.value)}
            placeholder="500"
            disabled={submitting}
          />
        </div>
      </div>

      <div className="form-field">
        <label htmlFor="signup-allergens">Allergens (comma-separated, optional)</label>
        <input
          id="signup-allergens"
          type="text"
          value={allergensInput}
          onChange={(e) => setAllergensInput(e.target.value)}
          placeholder="peanut, dairy, gluten"
          disabled={submitting}
        />
      </div>

      <div className="form-field">
        <label htmlFor="signup-address">Delivery Address (optional)</label>
        <input
          id="signup-address"
          type="text"
          maxLength={300}
          value={deliveryAddress}
          onChange={(e) => setDeliveryAddress(e.target.value)}
          placeholder="12 MG Road, Bengaluru"
          disabled={submitting}
        />
      </div>

      <button type="submit" className="btn-primary btn-full" disabled={submitting}>
        <UserPlus size={18} aria-hidden="true" />
        <span>{submitting ? "Creating account..." : "Create account"}</span>
      </button>

      <p className="auth-switch-text">
        Already have an account?{" "}
        <button
          type="button"
          className="btn-link"
          onClick={onSwitchToLogin}
          disabled={submitting}
        >
          Sign in
        </button>
      </p>
    </form>
  );
}
