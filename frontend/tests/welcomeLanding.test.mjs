import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  HERO_FOOD_ASSET,
  CRAVING_CARDS,
  buildCravingPrompt,
  buildDynamicSuggestions,
  shouldShowWelcomeLanding,
} from "../src/utils/welcomeFoodAssets.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_DIR = path.resolve(__dirname, "..");

test("shouldShowWelcomeLanding renders only for empty non-loading conversations", () => {
  assert.equal(shouldShowWelcomeLanding({ messagesCount: 0, isLoadingConversation: false }), true);
  assert.equal(shouldShowWelcomeLanding({ messagesCount: 1, isLoadingConversation: false }), false);
  assert.equal(shouldShowWelcomeLanding({ messagesCount: 0, isLoadingConversation: true }), false);
});

test("hero and craving food assets exist on disk with alt text and explicit dimensions", () => {
  assert.ok(HERO_FOOD_ASSET.alt.length > 10);
  assert.ok(HERO_FOOD_ASSET.width > 0 && HERO_FOOD_ASSET.height > 0);
  const heroDiskPath = path.join(FRONTEND_DIR, "public", HERO_FOOD_ASSET.imageSrc);
  assert.equal(fs.existsSync(heroDiskPath), true, `Missing hero image: ${heroDiskPath}`);

  assert.equal(CRAVING_CARDS.length, 6);
  assert.deepEqual(
    CRAVING_CARDS.map((c) => c.label),
    ["Biryani", "Pizza", "Burgers", "Indian food", "Desserts", "Snacks"]
  );

  for (const card of CRAVING_CARDS) {
    assert.ok(card.alt.length > 5, `Missing alt text on ${card.id}`);
    assert.ok(card.width > 0 && card.height > 0, `Missing dimensions on ${card.id}`);
    const diskPath = path.join(FRONTEND_DIR, "public", card.imageSrc);
    assert.equal(fs.existsSync(diskPath), true, `Missing asset: ${diskPath}`);
  }
});

test("buildCravingPrompt and buildDynamicSuggestions do not hardcode any city", () => {
  const noCityPrompt = buildCravingPrompt("biryani", {});
  assert.equal(noCityPrompt, "Find me some delicious biryani in my selected city.");
  assert.equal(/bengaluru|delhi|mumbai|hyderabad|chennai|pune/i.test(noCityPrompt), false);

  const unsupportedCityPrompt = buildCravingPrompt("pizza", { city: "Varanasi" });
  assert.equal(unsupportedCityPrompt, "Show me pizza options in my selected city.");

  const supportedCityPrompt = buildCravingPrompt("burgers", { city: "Hyderabad" });
  assert.equal(supportedCityPrompt, "Find burgers I can order in Hyderabad.");

  const suggestionsNoCity = buildDynamicSuggestions({});
  assert.ok(suggestionsNoCity.length >= 4);
  for (const item of suggestionsNoCity) {
    assert.equal(/bengaluru|delhi|mumbai|hyderabad|chennai|pune/i.test(item), false);
  }
});

test("components use accessible buttons, preserve composer input, and include reduced-motion CSS", () => {
  const chatPanelSrc = fs.readFileSync(
    path.join(FRONTEND_DIR, "src/components/chat/ChatPanel.jsx"),
    "utf8"
  );
  assert.match(chatPanelSrc, /function handleActivateComposer\(\)\s*\{\s*composerRef\.current\?\.focus\(\);/);
  assert.match(chatPanelSrc, /<WelcomeHero/);
  assert.match(chatPanelSrc, /<RestaurantCards/);
  assert.match(chatPanelSrc, /<MenuCards/);
  assert.match(chatPanelSrc, /<OrderPreviewCard/);

  const cravingCardsSrc = fs.readFileSync(
    path.join(FRONTEND_DIR, "src/components/chat/CravingCards.jsx"),
    "utf8"
  );
  assert.match(cravingCardsSrc, /<button[\s\S]*type="button"[\s\S]*className="craving-card"/);
  assert.match(cravingCardsSrc, /loading="lazy"/);

  const cssSrc = fs.readFileSync(
    path.join(FRONTEND_DIR, "src/styles/index.css"),
    "utf8"
  );
  assert.match(cssSrc, /@media \(prefers-reduced-motion: reduce\)[\s\S]*\.welcome-landing/);
});
