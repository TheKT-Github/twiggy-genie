import { useState } from "react";
import { ChevronDown, ChevronUp, Clock, MapPin, Star, UtensilsCrossed } from "lucide-react";
import { cleanRestaurantDescription } from "../../utils/foodHelpers";

const INITIAL_RESTAURANT_LIMIT = 4;

export default function RestaurantCards({ result, onSelectRestaurant, disabled }) {
  const [expanded, setExpanded] = useState(false);
  const restaurants = result?.restaurants;
  if (!Array.isArray(restaurants) || restaurants.length === 0) {
    return null;
  }

  const visibleRestaurants = expanded
    ? restaurants
    : restaurants.slice(0, INITIAL_RESTAURANT_LIMIT);
  const hasMore = restaurants.length > INITIAL_RESTAURANT_LIMIT;

  return (
    <div className="cards-section" aria-label="Restaurant results">
      <div className="menu-cards-header">
        <span>Restaurants found</span>
        <span className="menu-count">
          Showing {visibleRestaurants.length} of {restaurants.length}
        </span>
      </div>

      <div className="food-cards-grid">
        {visibleRestaurants.map((rest) => {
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

      {hasMore && (
        <button
          type="button"
          className="btn-show-more"
          onClick={() => setExpanded((prev) => !prev)}
        >
          {expanded ? (
            <>
              <ChevronUp size={15} aria-hidden="true" />
              <span>Show fewer restaurants</span>
            </>
          ) : (
            <>
              <ChevronDown size={15} aria-hidden="true" />
              <span>Show all {restaurants.length} restaurants</span>
            </>
          )}
        </button>
      )}
    </div>
  );
}
