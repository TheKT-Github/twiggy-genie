import test from "node:test";
import assert from "node:assert/strict";
import {
  isDishCompatibleWithProfile,
  isSupportedCity,
  SUPPORTED_CITIES,
} from "../src/utils/foodHelpers.js";

test("SUPPORTED_CITIES matches exact 6 dataset cities", () => {
  assert.deepEqual(SUPPORTED_CITIES, [
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Chennai",
    "Pune",
  ]);
  assert.equal(isSupportedCity("Bengaluru"), true);
  assert.equal(isSupportedCity("varanasi"), false);
});

test("isDishCompatibleWithProfile filters veg, jain, and canonicalized allergens", () => {
  const vegDish = { veg_type: "veg", jain_friendly: false, allergens: [] };
  const jainDish = { veg_type: "veg", jain_friendly: true, allergens: [] };
  const nonVegDish = { veg_type: "nonveg", jain_friendly: false, allergens: [] };
  const peanutDish = { veg_type: "veg", jain_friendly: true, allergens: ["peanut"] };

  assert.equal(isDishCompatibleWithProfile(vegDish, { diet: "veg", allergens: [] }), true);
  assert.equal(isDishCompatibleWithProfile(nonVegDish, { diet: "veg", allergens: [] }), false);
  assert.equal(isDishCompatibleWithProfile(vegDish, { diet: "jain", allergens: [] }), false);
  assert.equal(isDishCompatibleWithProfile(jainDish, { diet: "jain", allergens: [] }), true);
  assert.equal(
    isDishCompatibleWithProfile(peanutDish, { diet: "veg", allergens: ["peanuts"] }),
    false
  );
});
