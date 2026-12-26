import { useState } from "react";
import { ArrowRight, Sparkles } from "lucide-react";
import { isSupportedCity, SUPPORTED_CITIES } from "../../utils/foodHelpers";
import {
  HERO_FOOD_ASSET,
  buildDynamicSuggestions,
} from "../../utils/welcomeFoodAssets";
import CravingCards from "./CravingCards";

export default function WelcomeHero({
  user,
  isStreaming = false,
  onSelectPrompt,
  onActivateComposer,
}) {
  const [heroImgFailed, setHeroImgFailed] = useState(false);
  const citySupported = !user?.city || isSupportedCity(user.city);
  const suggestions = buildDynamicSuggestions(user);

  return (
    <div className="welcome-landing">
      <section className="welcome-hero" aria-label="Welcome to Twiggy Genie">
        <div className="welcome-hero-copy">
          <div className="welcome-hero-badge">
            <Sparkles size={14} className="welcome-sparkle-icon" aria-hidden="true" />
            <span>AI-Powered · English &amp; Hinglish</span>
          </div>

          <h1 className="welcome-hero-title">
            Good food.
            <br />
            <span>Better conversations.</span>
          </h1>

          <p className="welcome-hero-subtitle">
            Tell me what you&apos;re craving. I&apos;ll find the food you love, respect your
            preferences, and help you order.
          </p>

          <div className="welcome-profile-pill" aria-label="Active ordering preferences">
            <span>
              City: <strong>{citySupported ? user?.city || "Any supported" : user?.city}</strong>
            </span>
            <span aria-hidden="true">·</span>
            <span>
              Diet: <strong>{user?.diet || "veg"}</strong>
            </span>
            {Array.isArray(user?.allergens) && user.allergens.length > 0 && (
              <>
                <span aria-hidden="true">·</span>
                <span>
                  Avoiding: <strong>{user.allergens.join(", ")}</strong>
                </span>
              </>
            )}
          </div>

          {!citySupported && (
            <div className="welcome-city-notice" role="note">
              Your profile city (<strong>{user?.city}</strong>) is outside current dataset
              coverage ({SUPPORTED_CITIES.join(", ")}). Ask about any of those six cities or
              update your city in Profile.
            </div>
          )}

          <div className="welcome-hero-actions">
            <button
              type="button"
              className="welcome-cta-btn"
              onClick={onActivateComposer}
            >
              <span>Let&apos;s order something delicious</span>
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="welcome-hero-visual">
          <div className="welcome-hero-glow" aria-hidden="true" />
          <div className="welcome-hero-media">
            {!heroImgFailed ? (
              <img
                src={HERO_FOOD_ASSET.imageSrc}
                alt={HERO_FOOD_ASSET.alt}
                width={HERO_FOOD_ASSET.width}
                height={HERO_FOOD_ASSET.height}
                loading="eager"
                decoding="async"
                className="welcome-hero-img"
                onError={() => setHeroImgFailed(true)}
              />
            ) : (
              <div className="welcome-hero-fallback" aria-hidden="true">
                <span>{HERO_FOOD_ASSET.fallbackEmoji}</span>
              </div>
            )}
          </div>
          <div className="welcome-hero-sparkle-chip" aria-hidden="true">
            <Sparkles size={13} />
            <span>Genie Picks</span>
          </div>
        </div>
      </section>

      <CravingCards
        user={user}
        disabled={isStreaming}
        onSelectCraving={(prompt) => onSelectPrompt(prompt)}
      />

      <section className="welcome-suggestions" aria-label="Suggested prompts">
        <p className="welcome-suggestions-label">Try asking Genie:</p>
        <div className="welcome-suggestion-chips">
          {suggestions.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="welcome-suggestion-chip"
              disabled={isStreaming}
              onClick={() => onSelectPrompt(prompt)}
            >
              {prompt}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
