import { isSupportedCity } from "./foodHelpers.js";

export const HERO_FOOD_ASSET = Object.freeze({
  id: "biryani",
  title: "Hyderabadi Dum Biryani",
  imageSrc: "/assets/food/biryani.jpg",
  alt: "Aromatic saffron dum biryani garnished with caramelized onions and herbs in a dark bowl",
  width: 640,
  height: 640,
  fallbackEmoji: "🍛",
});

export const CRAVING_CARDS = Object.freeze([
  {
    id: "biryani",
    label: "Biryani",
    imageSrc: "/assets/food/biryani.jpg",
    alt: "Saffron dum biryani in a dark ceramic bowl",
    width: 400,
    height: 400,
    fallbackEmoji: "🍛",
  },
  {
    id: "pizza",
    label: "Pizza",
    imageSrc: "/assets/food/pizza.jpg",
    alt: "Wood-fired artisan cheese and basil margherita pizza",
    width: 400,
    height: 400,
    fallbackEmoji: "🍕",
  },
  {
    id: "burgers",
    label: "Burgers",
    imageSrc: "/assets/food/burger.jpg",
    alt: "Toasted brioche burger with melted cheddar and crisp greens",
    width: 400,
    height: 400,
    fallbackEmoji: "🍔",
  },
  {
    id: "indian",
    label: "Indian food",
    imageSrc: "/assets/food/indian.jpg",
    alt: "Paneer butter masala with fresh coriander and garlic naan",
    width: 400,
    height: 400,
    fallbackEmoji: "🍲",
  },
  {
    id: "desserts",
    label: "Desserts",
    imageSrc: "/assets/food/dessert.jpg",
    alt: "Warm gulab jamun and dark chocolate dessert with pistachios",
    width: 400,
    height: 400,
    fallbackEmoji: "🍨",
  },
  {
    id: "snacks",
    label: "Snacks",
    imageSrc: "/assets/food/snacks.jpg",
    alt: "Crispy golden samosas and seasoned fries with mint chutney",
    width: 400,
    height: 400,
    fallbackEmoji: "🍟",
  },
]);

/**
 * Build a profile-aware prompt for a craving card without hardcoding any city.
 */
export function buildCravingPrompt(cardId, user) {
  const hasSupportedCity = isSupportedCity(user?.city);
  const cityPhrase = hasSupportedCity ? `in ${user.city}` : "in my selected city";

  switch (cardId) {
    case "biryani":
      return `Find me some delicious biryani ${cityPhrase}.`;
    case "pizza":
      return `Show me pizza options ${cityPhrase}.`;
    case "burgers":
      return `Find burgers I can order ${cityPhrase}.`;
    case "indian":
      return "Find Indian food that matches my dietary preferences.";
    case "desserts":
      return `Find desserts I can order ${cityPhrase}.`;
    case "snacks":
      return "Find some tasty snacks within my preferences.";
    default:
      return `Find food options ${cityPhrase}.`;
  }
}

/**
 * Build honest capability-aligned quick suggestion chips.
 */
export function buildDynamicSuggestions(user) {
  const hasSupportedCity = isSupportedCity(user?.city);
  const citySuffix = hasSupportedCity ? ` in ${user.city}` : "";

  return [
    `Find me something spicy under ₹300${citySuffix}`,
    "I'm craving a cheesy pizza",
    "Find food that matches my dietary preferences",
    "Surprise me with dessert",
    "Find something within my budget",
    "Track my latest order",
  ];
}

/**
 * Only show the welcome landing experience when the chat is empty and not loading history.
 */
export function shouldShowWelcomeLanding({
  messagesCount = 0,
  isLoadingConversation = false,
} = {}) {
  return messagesCount === 0 && !isLoadingConversation;
}
