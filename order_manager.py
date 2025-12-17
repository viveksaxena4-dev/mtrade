# Order_Manager.py

import uuid
from config import MOCK_TRADING, logger

def place_order(client_or_config, symbol, action, price, quantity,
                order_type="MARKET", product="INTRADAY", instrument_token=None):
    """
    Unified order placement wrapper.
    - Uses instrument_token as canonical identifier if provided.
    - Returns a normalized dict with consistent keys.
    - Safe in both MOCK and LIVE modes.
    """
    if action not in ("BUY", "SELL"):
        logger.error(f"❌ Invalid action '{action}' for {symbol}")
        return {"status": "error", "reason": "invalid_action", "symbol": symbol, "instrument_token": instrument_token}

    try:
        qty = int(quantity)
    except Exception:
        logger.error(f"❌ Invalid quantity {quantity} for {symbol}")
        return {"status": "error", "reason": "invalid_quantity", "symbol": symbol, "instrument_token": instrument_token}

    if MOCK_TRADING:
        order_id = f"MOCK-{uuid.uuid4().hex[:8]}"
        id_used = instrument_token or symbol
        logger.info(f"[MOCK] {action} {qty} {id_used} [{order_type}/{product}]")
        return {
            "mock": True,
            "status": "accepted",
            "symbol": symbol,
            "instrument_token": instrument_token,
            "qty": qty,
            "action": action,
            "order_id": order_id
        }

    try:
        # Prefer instrument_token if available
        response = client_or_config.place_order(
            transaction_type=action,
            quantity=qty,
            symbol=symbol if instrument_token is None else None,
            instrument_token=instrument_token,
            order_type=order_type,
            product=product,
            price=price if order_type == "LIMIT" else None
        )
        order_id = None
        status = "submitted"
        if response:
            # Normalize response
            order_id = getattr(response, "order_id", None) or getattr(response, "id", None)
            status = getattr(response, "status", "submitted")

        id_used = instrument_token or symbol
        logger.info(f"✅ LIVE ORDER: {action} {qty} {id_used} [{order_type}/{product}] id={order_id}")
        return {
            "mock": False,
            "status": status,
            "symbol": symbol,
            "instrument_token": instrument_token,
            "qty": qty,
            "action": action,
            "order_id": order_id,
            "raw": response
        }
    except Exception as e:
        logger.error(f"❌ place_order failed {symbol}: {e}")
        return {"status": "error", "reason": str(e), "symbol": symbol, "instrument_token": instrument_token, "qty": qty, "action": action}
