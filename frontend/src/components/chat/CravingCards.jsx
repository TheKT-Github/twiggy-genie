import { useState } from "react";
import { CRAVING_CARDS, buildCravingPrompt } from "../../utils/welcomeFoodAssets";

export default function CravingCards({ user, disabled = false, onSelectCraving }) {
  const [failedIds, setFailedIds] = useState(() => new Set());

  function handleImageError(id) {
    setFailedIds((prev) => {
      if (prev.has(id)) return prev;
      const next = new Set(prev);
      next.add(id);
      return next;
    });
  }

  return (
    <section className="cravings-section" aria-label="Quick food cravings">
      <div className="cravings-header">
        <span className="cravings-eyebrow">Popular cravings</span>
        <span className="cravings-hint">Click any dish to ask Genie</span>
      </div>

      <div className="craving-grid">
        {CRAVING_CARDS.map((card, index) => {
          const hasFailed = failedIds.has(card.id);
          return (
            <button
              key={card.id}
              type="button"
              className="craving-card"
              style={{ "--stagger-index": index }}
              disabled={disabled}
              onClick={() => onSelectCraving(buildCravingPrompt(card.id, user), card)}
            >
              <div className="craving-card-media">
                {!hasFailed ? (
                  <img
                    src={card.imageSrc}
                    alt={card.alt}
                    width={card.width}
                    height={card.height}
                    loading="lazy"
                    decoding="async"
                    className="craving-card-img"
                    onError={() => handleImageError(card.id)}
                  />
                ) : (
                  <span className="craving-card-fallback" aria-hidden="true">
                    {card.fallbackEmoji}
                  </span>
                )}
              </div>
              <span className="craving-card-label">{card.label}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
