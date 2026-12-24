import { useState } from "react";
import { AlertCircle, Check, Clock, Flame, Plus, Star } from "lucide-react";

const VEG_BADGE_LABELS = {
  veg: "Veg",
  egg: "Egg",
  nonveg: "Non-Veg",
};

export default function MenuCards({ result, onAddDish }) {
  const dishes = result?.dishes;
  const restaurant = result?.restaurant;
  const [addingId, setAddingId] = useState(null);
  const [addedId, setAddedId] = useState(null);
  const [dishErrors, setDishErrors] = useState({});

  if (!Array.isArray(dishes) || dishes.length === 0) {
    return null;
  }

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
      {restaurant?.name && (
        <div className="menu-cards-header">
          <span>Menu · {restaurant.name}</span>
          <span className="menu-count">{dishes.length} dishes</span>
        </div>
      )}

      <div className="food-cards-grid">
        {dishes.slice(0, 8).map((dish) => {
          const isAdding = addingId === dish.id;
          const isAdded = addedId === dish.id;
          const errMsg = dishErrors[dish.id];

          return (
            <div key={dish.id} className="food-card dish-card">
              <div className="food-card-top">
                <div>
                  <div className="dish-badges">
                    <span className={`diet-badge diet-${dish.veg_type}`}>
                      {VEG_BADGE_LABELS[dish.veg_type] || dish.veg_type}
                    </span>
                    {dish.jain_friendly && (
                      <span className="diet-badge diet-jain">Jain</span>
                    )}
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
                disabled={isAdding || (restaurant && !restaurant.is_open)}
              >
                {isAdded ? <Check size={14} aria-hidden="true" /> : <Plus size={14} aria-hidden="true" />}
                <span>
                  {isAdding ? "Adding..." : isAdded ? "Added" : "Add to Cart"}
                </span>
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
