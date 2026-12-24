import { Clock, MapPin, Star, UtensilsCrossed } from "lucide-react";
import { cleanRestaurantDescription } from "../../utils/foodHelpers";

export default function RestaurantCards({ result, onSelectRestaurant, disabled }) {
  const restaurants = result?.restaurants;
  if (!Array.isArray(restaurants) || restaurants.length === 0) {
    return null;
  }

  return (
    <div className="food-cards-grid" aria-label="Restaurant results">
      {restaurants.slice(0, 6).map((rest) => {
        const priceSymbols = "₹".repeat(Math.max(1, Math.min(4, rest.price_band || 2)));
        const desc = cleanRestaurantDescription(rest.description);

        return (
          <div key={rest.id} className="food-card restaurant-card">
            <div className="food-card-top">
              <div>
                <h4 className="food-card-title">{rest.name}</h4>
                <span className="food-card-sub">
                  {rest.cuisine} · {priceSymbols}
                </span>
              </div>
              <span className={`status-badge ${rest.is_open ? "is-open" : "is-closed"}`}>
                {rest.is_open ? "Open" : "Closed"}
              </span>
            </div>

            <div className="food-card-meta">
              <span className="meta-chip">
                <Star size={13} aria-hidden="true" />
                <span>{Number(rest.rating).toFixed(1)}</span>
              </span>
              <span className="meta-chip">
                <MapPin size={13} aria-hidden="true" />
                <span>{rest.city}</span>
              </span>
              {rest.estimated_eta_minutes != null && (
                <span className="meta-chip" title={rest.eta_note || "Estimated delivery time"}>
                  <Clock size={13} aria-hidden="true" />
                  <span>~{rest.estimated_eta_minutes} min</span>
                </span>
              )}
            </div>

            {desc && <p className="food-card-desc">{desc}</p>}

            <button
              type="button"
              className="btn-card-action"
              onClick={() => onSelectRestaurant(rest)}
              disabled={disabled || !rest.is_open}
            >
              <UtensilsCrossed size={14} aria-hidden="true" />
              <span>{rest.is_open ? "View Menu" : "Currently Closed"}</span>
            </button>
          </div>
        );
      })}
    </div>
  );
}
