import { useState } from "react";
import { AlertCircle, Check, ChevronDown, ChevronUp, Clock, Flame, Plus, Star } from "lucide-react";
import { isDishCompatibleWithProfile } from "../../utils/foodHelpers";

const VEG_BADGE_LABELS = {
  veg: "Veg",
  egg: "Egg",
  nonveg: "Non-Veg",
};

const INITIAL_MENU_LIMIT = 6;

export default function MenuCards({ result, user, onAddDish }) {
  const dishes = result?.dishes;
  const restaurant = result?.restaurant;
  const [addingId, setAddingId] = useState(null);
  const [addedId, setAddedId] = useState(null);
  const [dishErrors, setDishErrors] = useState({});
  const [expanded, setExpanded] = useState(false);
  const [showAllUnfiltered, setShowAllUnfiltered] = useState(false);

  if (!Array.isArray(dishes) || dishes.length === 0) {
    return null;
  }

  const compatibleDishes = user
    ? dishes.filter((d) => isDishCompatibleWithProfile(d, user))
    : dishes;
  const hasIncompatible = compatibleDishes.length < dishes.length;
  const activePool =
    !showAllUnfiltered && compatibleDishes.length > 0 ? compatibleDishes : dishes;
  const visibleDishes = expanded ? activePool : activePool.slice(0, INITIAL_MENU_LIMIT);
  const hasMore = activePool.length > INITIAL_MENU_LIMIT;

  async function handleAdd(dish) {
    setDishErrors((prev) => ({ ...prev, [dish.id]: "" }));
    setAddingId(dish.id);
    try {
      await onAddDish(dish.id, 1);
      setAddedId(dish.id);
      setTimeout(() => {
        setAddedId((curr) => (curr === dish.id ? null : curr));
      }, 1500);
    } catch (err) {
      setDishErrors((prev) => ({
        ...prev,
        [dish.id]: err?.message || "Could not add dish to cart.",
      }));
    } finally {
      setAddingId(null);
    }
  }

  return (
    <div className="menu-cards-section" aria-label="Menu items">
      <div className="menu-cards-header">
        <span>{restaurant?.name ? `Menu · ${restaurant.name}` : "Menu items"}</span>
        <div className="menu-header-controls">
          <span className="menu-count">
            Showing {visibleDishes.length} of {activePool.length}
          </span>
          {hasIncompatible && (
            <button
              type="button"
              className="btn-filter-toggle"
              onClick={() => setShowAllUnfiltered((prev) => !prev)}
            >
              {showAllUnfiltered
                ? `Matching profile (${compatibleDishes.length})`
                : `Show all (${dishes.length})`}
            </button>
          )}
        </div>
      </div>

      <div className="food-cards-grid">
        {visibleDishes.map((dish) => {
          const isAdding = addingId === dish.id;
          const isAdded = addedId === dish.id;
          const errMsg = dishErrors[dish.id];
          const isCompatible = !user || isDishCompatibleWithProfile(dish, user);

          return (
            <div
              key={dish.id}
              className={`food-card dish-card ${!isCompatible ? "is-incompatible" : ""}`}
            >
              <div className="food-card-top">
                <div>
                  <div className="dish-badges">
                    <span className={`diet-badge diet-${dish.veg_type}`}>
                      {VEG_BADGE_LABELS[dish.veg_type] || dish.veg_type}
                    </span>
                    {dish.jain_friendly && (
                      <span className="diet-badge diet-jain">Jain</span>
                    )}
                    <span className="dish-id-badge" title="Unique Dish ID">
                      #{dish.id}
                    </span>
                  </div>
                  <h4 className="food-card-title">{dish.name}</h4>
                </div>
                <strong className="dish-price">₹{dish.price}</strong>
              </div>

              <div className="food-card-meta">
                <span className="meta-chip">
                  <Star size={13} aria-hidden="true" />
                  <span>{Number(dish.rating).toFixed(1)}</span>
                </span>
                <span className="meta-chip">
                  <Clock size={13} aria-hidden="true" />
                  <span>{dish.prep_minutes}m prep</span>
                </span>
                <span className="meta-chip">
                  <Flame size={13} aria-hidden="true" />
                  <span>Spice {dish.spice_level}/5</span>
                </span>
              </div>

              {Array.isArray(dish.allergens) && dish.allergens.length > 0 && (
                <p className="dish-allergens">
                  Allergens: {dish.allergens.join(", ")}
                </p>
              )}

              {!isCompatible && (
                <p className="dish-card-error" role="note">
                  <AlertCircle size={13} aria-hidden="true" />
                  <span>Restricted by your diet or allergen profile</span>
                </p>
              )}

              {errMsg && (
                <p className="dish-card-error" role="alert">
                  <AlertCircle size={13} aria-hidden="true" />
                  <span>{errMsg}</span>
                </p>
              )}

              <button
                type="button"
                className={`btn-card-action ${isAdded ? "is-added" : ""}`}
                onClick={() => handleAdd(dish)}
                disabled={isAdding || !isCompatible || (restaurant && !restaurant.is_open)}
              >
                {isAdded ? <Check size={14} aria-hidden="true" /> : <Plus size={14} aria-hidden="true" />}
                <span>
                  {!isCompatible
                    ? "Restricted"
                    : isAdding
                      ? "Adding..."
                      : isAdded
                        ? "Added"
                        : "Add to Cart"}
                </span>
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
              <span>Show fewer dishes</span>
            </>
          ) : (
            <>
              <ChevronDown size={15} aria-hidden="true" />
              <span>Show all {activePool.length} dishes</span>
            </>
          )}
        </button>
      )}
    </div>
  );
}
