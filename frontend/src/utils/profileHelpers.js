/**
 * Pure validation and formatting helpers for the User Profile & Preferences form.
 * Matches backend `UserProfileUpdate` and `DietType` Pydantic schemas.
 */

export const SUPPORTED_DIETS = [
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain (veg & jain_friendly)" },
  { value: "eggetarian", label: "Eggetarian (veg & egg)" },
  { value: "nonveg", label: "Non-Vegetarian" },
];

export const COMMON_ALLERGENS = [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
];

const VALID_DIET_SET = new Set(SUPPORTED_DIETS.map((d) => d.value));

export function normalizeAllergenToken(raw) {
  if (typeof raw !== "string") return "";
  return raw.trim().toLowerCase();
}

export function addAllergen(currentList, rawAllergen) {
  const cleaned = normalizeAllergenToken(rawAllergen);
  if (!cleaned) return Array.isArray(currentList) ? currentList : [];
  const base = Array.isArray(currentList) ? currentList : [];
  if (base.includes(cleaned)) return base;
  return [...base, cleaned];
}

export function removeAllergen(currentList, targetAllergen) {
  const cleaned = normalizeAllergenToken(targetAllergen);
  if (!Array.isArray(currentList)) return [];
  return currentList.filter((item) => item !== cleaned);
}

export function profileToFormState(profile) {
  if (!profile) {
    return {
      name: "",
      email: "",
      city: "",
      diet: "veg",
      allergens: [],
      delivery_address: "",
      default_budget: "",
    };
  }
  return {
    name: profile.name || "",
    email: profile.email || "",
    city: profile.city || "",
    diet: VALID_DIET_SET.has(profile.diet) ? profile.diet : "veg",
    allergens: Array.isArray(profile.allergens)
      ? profile.allergens.map(normalizeAllergenToken).filter(Boolean)
      : [],
    delivery_address: profile.delivery_address || "",
    default_budget:
      profile.default_budget != null ? String(profile.default_budget) : "",
  };
}

/**
 * Validate form values against backend `UserProfileUpdate` constraints.
 * Returns `{ valid: boolean, error: string | null, payload: object | null }`.
 */
export function validateAndBuildProfilePayload(formState) {
  const name = (formState.name || "").trim();
  const city = (formState.city || "").trim();
  const deliveryAddress = (formState.delivery_address || "").trim();
  const diet = formState.diet;

  if (!name || name.length > 100) {
    return {
      valid: false,
      error: "Name is required and must be 100 characters or fewer.",
      payload: null,
    };
  }

  if (!city || city.length > 80) {
    return {
      valid: false,
      error: "City is required and must be 80 characters or fewer.",
      payload: null,
    };
  }

  if (!VALID_DIET_SET.has(diet)) {
    return {
      valid: false,
      error: "Please select a valid dietary preference.",
      payload: null,
    };
  }

  if (deliveryAddress.length > 300) {
    return {
      valid: false,
      error: "Delivery address must be 300 characters or fewer.",
      payload: null,
    };
  }

  let defaultBudget = null;
  const rawBudget = String(formState.default_budget ?? "").trim();
  if (rawBudget !== "") {
    const parsed = Number(rawBudget);
    if (!Number.isInteger(parsed) || parsed <= 0) {
      return {
        valid: false,
        error: "Default budget must be a positive whole number.",
        payload: null,
      };
    }
    defaultBudget = parsed;
  }

  const allergens = [];
  const seen = new Set();
  for (const item of formState.allergens || []) {
    const cleaned = normalizeAllergenToken(item);
    if (cleaned && !seen.has(cleaned)) {
      seen.add(cleaned);
      allergens.push(cleaned);
    }
  }

  return {
    valid: true,
    error: null,
    payload: {
      name,
      city,
      diet,
      allergens,
      delivery_address: deliveryAddress,
      default_budget: defaultBudget,
    },
  };
}
