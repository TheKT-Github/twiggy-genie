import { Minus, Plus, RefreshCw, ShoppingBag, Trash2 } from "lucide-react";

export default function CartPanel({
  cart,
  loading,
  mutatingId,
  error,
  isStreaming,
  onUpdateQuantity,
  onRemoveItem,
  onClearCart,
  onRefreshCart,
  onRequestPreview,
}) {
  const items = cart?.items || [];
  const hasItems = items.length > 0;

  return (
    <div className="cart-panel-body">
      <div className="cart-header">
        <div className="cart-header-title">
          <ShoppingBag size={18} aria-hidden="true" />
          <h2>Your Cart</h2>
          {hasItems && (
            <span className="cart-count-pill">{cart.item_count}</span>
          )}
        </div>

        <button
          type="button"
          className="icon-btn-subtle"
          onClick={onRefreshCart}
          disabled={loading}
          aria-label="Refresh cart"
          title="Refresh cart"
        >
          <RefreshCw size={15} className={loading ? "tool-icon is-spinning" : ""} />
        </button>
      </div>

      {error && (
        <div className="cart-error-banner" role="alert">
          {error}
        </div>
      )}

      {!hasItems ? (
        <div className="cart-empty-shell">
          <div className="cart-empty-icon" aria-hidden="true">
            <ShoppingBag size={28} />
          </div>
          <h3>Cart is empty</h3>
          <p>
            Ask Genie for a restaurant menu or click &ldquo;Add to Cart&rdquo; on any dish card to get started.
          </p>
        </div>
      ) : (
        <>
          {cart.restaurant_name && (
            <div className="cart-restaurant-banner">
              <span className="cart-restaurant-label">Ordering from</span>
              <strong>{cart.restaurant_name}</strong>
            </div>
          )}

          <ul className="cart-items-list">
            {items.map((item) => {
              const busy = mutatingId === item.dish_id;
              return (
                <li key={item.dish_id} className="cart-item-row">
                  <div className="cart-item-info">
                    <span className="cart-item-name">{item.name}</span>
                    <span className="cart-item-price">
                      ₹{item.unit_price} each · ₹{item.line_total}
                    </span>
                  </div>

                  <div className="cart-item-controls">
                    <button
                      type="button"
                      className="qty-btn"
                      onClick={() =>
                        item.quantity > 1
                          ? onUpdateQuantity(item.dish_id, item.quantity - 1)
                          : onRemoveItem(item.dish_id)
                      }
                      disabled={busy}
                      aria-label={`Decrease quantity of ${item.name}`}
                    >
                      <Minus size={13} />
                    </button>
                    <span className="qty-value">{item.quantity}</span>
                    <button
                      type="button"
                      className="qty-btn"
                      onClick={() => onUpdateQuantity(item.dish_id, item.quantity + 1)}
                      disabled={busy}
                      aria-label={`Increase quantity of ${item.name}`}
                    >
                      <Plus size={13} />
                    </button>
                    <button
                      type="button"
                      className="qty-btn is-remove"
                      onClick={() => onRemoveItem(item.dish_id)}
                      disabled={busy}
                      aria-label={`Remove ${item.name}`}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>

          <div className="cart-footer">
            <div className="cart-subtotal-row">
              <span>Subtotal</span>
              <strong>₹{cart.subtotal}</strong>
            </div>

            <button
              type="button"
              className="btn-primary btn-full"
              onClick={onRequestPreview}
              disabled={isStreaming}
            >
              Preview Order with Genie
            </button>

            <button
              type="button"
              className="btn-clear-cart"
              onClick={onClearCart}
              disabled={mutatingId === "__clear__"}
            >
              Clear Cart
            </button>
          </div>
        </>
      )}
    </div>
  );
}
