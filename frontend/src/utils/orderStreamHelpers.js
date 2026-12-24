const TERMINAL_STATUSES = new Set(["DELIVERED", "CANCELLED"]);

/**
 * Merge a streamed order update into the existing orders list without duplicates.
 */
export function applyOrderStreamUpdate(orders, updatedOrder) {
  if (!updatedOrder || !updatedOrder.order_id) {
    return Array.isArray(orders) ? orders : [];
  }
  const current = Array.isArray(orders) ? orders : [];
  const exists = current.some((o) => o.order_id === updatedOrder.order_id);
  if (!exists) {
    return [updatedOrder, ...current];
  }
  return current.map((o) =>
    o.order_id === updatedOrder.order_id ? updatedOrder : o
  );
}

/**
 * Manage a single active SSE order stream with stale-event protection,
 * clean abort on switch/logout/unmount, and bounded reconnection.
 */
export function createOrderStreamManager({
  streamFn,
  onOrderUpdate,
  onConnectionChange,
  reconnectDelayMs = 1500,
  maxReconnects = 3,
}) {
  let activeController = null;
  let activeOrderId = null;
  let activeEpoch = 0;
  let reconnectTimer = null;
  let disposed = false;

  function clearReconnectTimer() {
    if (reconnectTimer !== null) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
  }

  function setStatus(status) {
    if (typeof onConnectionChange === "function") {
      onConnectionChange(status);
    }
  }

  function stop(nextStatus = "disconnected") {
    activeEpoch += 1;
    activeOrderId = null;
    clearReconnectTimer();
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
    if (nextStatus) {
      setStatus(nextStatus);
    }
  }

  function start(orderId, attempt = 0) {
    if (disposed || !orderId) {
      stop("disconnected");
      return;
    }

    // Avoid duplicate subscription if already streaming this exact order
    if (activeOrderId === orderId && activeController && attempt === 0) {
      return;
    }

    clearReconnectTimer();
    if (activeController) {
      activeController.abort();
      activeController = null;
    }

    const epoch = ++activeEpoch;
    activeOrderId = orderId;
    const controller = new AbortController();
    activeController = controller;
    setStatus(attempt > 0 ? "reconnecting" : "connecting");

    let reachedTerminal = false;

    Promise.resolve(
      streamFn(orderId, {
        signal: controller.signal,
        onEvent: ({ event, data }) => {
          if (disposed || epoch !== activeEpoch || activeOrderId !== orderId) {
            return;
          }
          if (data && data.order_id && data.order_id !== orderId) {
            return;
          }

          if (event === "status" && data) {
            if (typeof onOrderUpdate === "function") {
              onOrderUpdate(data);
            }
            if (TERMINAL_STATUSES.has(data.status)) {
              reachedTerminal = true;
              setStatus("terminal");
            } else {
              setStatus("live");
            }
          } else if (event === "heartbeat") {
            setStatus("live");
          } else if (event === "done") {
            reachedTerminal = true;
            setStatus("terminal");
          } else if (event === "error") {
            setStatus("disconnected");
          }
        },
      })
    )
      .then(() => {
        if (disposed || epoch !== activeEpoch || controller.signal.aborted) {
          return;
        }
        activeController = null;
        if (reachedTerminal) {
          setStatus("terminal");
          return;
        }
        if (attempt < maxReconnects) {
          setStatus("reconnecting");
          reconnectTimer = setTimeout(() => {
            if (!disposed && epoch === activeEpoch && activeOrderId === orderId) {
              start(orderId, attempt + 1);
            }
          }, reconnectDelayMs);
        } else {
          setStatus("disconnected");
        }
      })
      .catch((err) => {
        if (disposed || epoch !== activeEpoch || controller.signal.aborted) {
          return;
        }
        if (err && err.name === "AbortError") {
          return;
        }
        activeController = null;
        if (err && (err.status === 401 || err.status === 404)) {
          setStatus("disconnected");
          return;
        }
        if (attempt < maxReconnects) {
          setStatus("reconnecting");
          reconnectTimer = setTimeout(() => {
            if (!disposed && epoch === activeEpoch && activeOrderId === orderId) {
              start(orderId, attempt + 1);
            }
          }, reconnectDelayMs);
        } else {
          setStatus("disconnected");
        }
      });
  }

  function dispose() {
    disposed = true;
    stop(null);
  }

  return {
    start,
    stop,
    dispose,
    getActiveOrderId: () => activeOrderId,
  };
}
