import { useEffect, useState } from "react";
import { CheckCircle2, Plus, SlidersHorizontal, X } from "lucide-react";
import { getUserProfile, updateUserProfile } from "../../api/auth";
import {
  addAllergen,
  COMMON_ALLERGENS,
  profileToFormState,
  removeAllergen,
  SUPPORTED_DIETS,
  validateAndBuildProfilePayload,
} from "../../utils/profileHelpers";

export default function ProfileModal({ isOpen, user, onProfileSaved, onClose }) {
  const [form, setForm] = useState(() => profileToFormState(user));
  const [customAllergen, setCustomAllergen] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");

  useEffect(() => {
    if (!isOpen) return undefined;

    function handleKeyDown(event) {
      if (event.key === "Escape" && !saving) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, saving, onClose]);

  useEffect(() => {
    if (!isOpen) return undefined;
    let active = true;

    setForm(profileToFormState(user));
    setError("");
    setSuccessMsg("");
    setLoading(true);

    getUserProfile()
      .then((fresh) => {
        if (active) {
          setForm(profileToFormState(fresh));
        }
      })
      .catch((err) => {
        if (active) {
          setError(err?.message || "Could not refresh profile from server.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
    // Only refresh when the modal opens; depending on `user` would wipe `successMsg` on save.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  if (!isOpen) return null;

  function handleToggleAllergen(allergen) {
    setSuccessMsg("");
    setForm((prev) => ({
      ...prev,
      allergens: prev.allergens.includes(allergen)
        ? removeAllergen(prev.allergens, allergen)
        : addAllergen(prev.allergens, allergen),
    }));
  }

  function handleAddCustomAllergen() {
    if (!customAllergen.trim()) return;
    setSuccessMsg("");
    setForm((prev) => ({
      ...prev,
      allergens: addAllergen(prev.allergens, customAllergen),
    }));
    setCustomAllergen("");
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (saving) return;

    setError("");
    setSuccessMsg("");

    const check = validateAndBuildProfilePayload(form);
    if (!check.valid) {
      setError(check.error);
      return;
    }

    setSaving(true);
    try {
      const updated = await updateUserProfile(check.payload);
      setForm(profileToFormState(updated));
      onProfileSaved(updated);
      setSuccessMsg("Preferences saved. Genie and cart guardrails will use them immediately.");
    } catch (err) {
      setError(err?.message || "Could not save profile changes.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="profile-modal-title"
    >
      <div className="modal-card modal-card-wide">
        <div className="modal-header">
          <div className="modal-title-wrap">
            <SlidersHorizontal size={18} aria-hidden="true" />
            <h3 id="profile-modal-title">Profile &amp; Preferences</h3>
          </div>
          <button
            type="button"
            className="icon-btn-subtle"
            onClick={onClose}
            disabled={saving}
            aria-label="Close profile dialog"
          >
            <X size={16} />
          </button>
        </div>

        {loading && (
          <p className="profile-loading-note" role="status">
            Loading latest profile...
          </p>
        )}

        {error && (
          <div className="alert-error" role="alert">
            {error}
          </div>
        )}

        {successMsg && (
          <div className="alert-success" role="status">
            <CheckCircle2 size={16} aria-hidden="true" />
            <span>{successMsg}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="modal-form" noValidate>
          <div className="form-field">
            <label htmlFor="profile-email">Email (read-only)</label>
            <input
              id="profile-email"
              type="email"
              value={form.email}
              readOnly
              disabled
              className="input-readonly"
            />
          </div>

          <div className="form-row-2">
            <div className="form-field">
              <label htmlFor="profile-name">Full Name</label>
              <input
                id="profile-name"
                type="text"
                maxLength={100}
                required
                value={form.name}
                onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                disabled={saving}
              />
            </div>

            <div className="form-field">
              <label htmlFor="profile-city">City</label>
              <input
                id="profile-city"
                type="text"
                maxLength={80}
                required
                value={form.city}
                onChange={(e) => setForm((p) => ({ ...p, city: e.target.value }))}
                disabled={saving}
              />
            </div>
          </div>

          <div className="form-row-2">
            <div className="form-field">
              <label htmlFor="profile-diet">Dietary Preference</label>
              <select
                id="profile-diet"
                value={form.diet}
                onChange={(e) => setForm((p) => ({ ...p, diet: e.target.value }))}
                disabled={saving}
              >
                {SUPPORTED_DIETS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-field">
              <label htmlFor="profile-budget">Default Budget (₹, optional)</label>
              <input
                id="profile-budget"
                type="number"
                min="1"
                step="1"
                value={form.default_budget}
                onChange={(e) =>
                  setForm((p) => ({ ...p, default_budget: e.target.value }))
                }
                placeholder="500"
                disabled={saving}
              />
            </div>
          </div>

          <div className="form-field">
            <label htmlFor="profile-address">Delivery Address</label>
            <input
              id="profile-address"
              type="text"
              maxLength={300}
              value={form.delivery_address}
              onChange={(e) =>
                setForm((p) => ({ ...p, delivery_address: e.target.value }))
              }
              placeholder="12 MG Road, Bengaluru"
              disabled={saving}
            />
          </div>

          <div className="form-field">
            <span className="field-label-text">Allergens</span>
            <div className="allergen-chips-grid" role="group" aria-label="Common allergens">
              {COMMON_ALLERGENS.map((item) => {
                const selected = form.allergens.includes(item);
                return (
                  <button
                    key={item}
                    type="button"
                    className={`allergen-chip ${selected ? "is-selected" : ""}`}
                    onClick={() => handleToggleAllergen(item)}
                    aria-pressed={selected}
                    disabled={saving}
                  >
                    {item}
                  </button>
                );
              })}
            </div>

            {form.allergens.some((a) => !COMMON_ALLERGENS.includes(a)) && (
              <div className="custom-allergens-row">
                {form.allergens
                  .filter((a) => !COMMON_ALLERGENS.includes(a))
                  .map((custom) => (
                    <button
                      key={custom}
                      type="button"
                      className="allergen-chip is-selected"
                      onClick={() => handleToggleAllergen(custom)}
                      disabled={saving}
                      title="Click to remove"
                    >
                      {custom} ×
                    </button>
                  ))}
              </div>
            )}

            <div className="custom-allergen-add">
              <input
                type="text"
                value={customAllergen}
                onChange={(e) => setCustomAllergen(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleAddCustomAllergen();
                  }
                }}
                placeholder="Add another allergen (e.g. sesame)"
                aria-label="Add custom allergen"
                disabled={saving}
              />
              <button
                type="button"
                className="btn-secondary btn-compact"
                onClick={handleAddCustomAllergen}
                disabled={saving || !customAllergen.trim()}
              >
                <Plus size={14} aria-hidden="true" />
                <span>Add</span>
              </button>
            </div>
          </div>

          <div className="modal-actions">
            <button
              type="button"
              className="btn-secondary"
              onClick={onClose}
              disabled={saving}
            >
              Close
            </button>
            <button type="submit" className="btn-primary" disabled={saving}>
              {saving ? "Saving..." : "Save Preferences"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
