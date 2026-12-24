import test from "node:test";
import assert from "node:assert/strict";
import {
  addAllergen,
  profileToFormState,
  removeAllergen,
  validateAndBuildProfilePayload,
} from "../src/utils/profileHelpers.js";
import {
  normalizeConversationList,
  restoreConversationDetail,
} from "../src/utils/conversationHelpers.js";

test("profile helpers handle allergen add/remove and validation", () => {
  let list = addAllergen([], "  Peanut ");
  list = addAllergen(list, "PEANUT");
  list = addAllergen(list, "dairy");
  assert.deepEqual(list, ["peanut", "dairy"]);

  list = removeAllergen(list, "Peanut");
  assert.deepEqual(list, ["dairy"]);

  const form = profileToFormState({
    name: "Asha",
    email: "asha@example.com",
    city: "Bengaluru",
    diet: "jain",
    allergens: ["Dairy"],
    delivery_address: "12 MG Road",
    default_budget: 600,
  });
  assert.equal(form.diet, "jain");
  assert.equal(form.default_budget, "600");

  const valid = validateAndBuildProfilePayload(form);
  assert.equal(valid.valid, true);
  assert.equal(valid.payload.default_budget, 600);
  assert.equal("email" in valid.payload, false);

  const badBudget = validateAndBuildProfilePayload({ ...form, default_budget: "-10" });
  assert.equal(badBudget.valid, false);

  const badDiet = validateAndBuildProfilePayload({ ...form, diet: "keto" });
  assert.equal(badDiet.valid, false);
});

test("conversation helpers normalize lists, restore history, and omit confirmation_id", () => {
  assert.deepEqual(normalizeConversationList(null), []);
  assert.deepEqual(normalizeConversationList({ conversations: [] }), []);

  const list = normalizeConversationList({
    conversations: [
      {
        conversation_id: "CONV-1",
        title: "",
        message_count: 2,
        has_pending_confirmation: true,
        updated_at: "2026-12-24T10:00:00Z",
      },
    ],
  });
  assert.equal(list[0].title, "Untitled conversation");
  assert.equal(list[0].has_pending_confirmation, true);

  const restored = restoreConversationDetail({
    conversation_id: "CONV-1",
    messages: [
      { role: "user", content: "Hi", tool_events: [] },
      {
        role: "assistant",
        content: "Here is your preview.",
        tool_events: [
          {
            tool_name: "preview_order",
            status: "success",
            result: { restaurant_name: "Chaat Hub 1", total: 368 },
          },
        ],
      },
    ],
    pending_confirmation: {
      confirmation_id: "RAW-SECRET-CONFIRMATION",
      restaurant_name: "Chaat Hub 1",
      subtotal: 343,
      delivery_fee: 25,
      total: 368,
      eta_minutes: 25,
    },
  });

  assert.equal(restored.conversationId, "CONV-1");
  assert.equal(restored.messages.length, 2);
  assert.equal(restored.messages[1].toolEvents[0].tool_name, "preview_order");
  assert.equal(restored.pendingConfirmation.total, 368);
  assert.equal("confirmation_id" in restored.pendingConfirmation, false);
});
