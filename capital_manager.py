#capital_manager.py

from config import logger, PER_TRADE_CAPITAL, MAX_TOTAL_CAPITAL, LOT_SIZE, TICK_SIZE

def get_active_capital(open_positions):
    """
    Computes active capital from open positions.
    Expects tuples like (symbol, action, entry_price, quantity, peak_price).
    """
    total = 0.0
    for pos in open_positions or []:
        try:
            _, _, entry_price, quantity, _ = pos
            total += float(entry_price or 0.0) * int(quantity or 0)
        except Exception:
            continue
    return total

def can_place_trade(instrument_token, ltp, open_positions, max_price,
                    per_trade_capital=PER_TRADE_CAPITAL,
                    max_total_capital=MAX_TOTAL_CAPITAL,
                    lot_size=LOT_SIZE, tick_size=TICK_SIZE,
                    logger=logger):
    if ltp is None:
        logger.info(f"⛔ {instrument_token}: LTP is None")
        return False, 0, "NO_LTP"

    try:
        ltp = float(ltp)
    except Exception:
        logger.info(f"⛔ {instrument_token}: LTP invalid {ltp}")
        return False, 0, "INVALID_LTP"

    if ltp > max_price:
        logger.info(f"⛔ {instrument_token}: LTP ₹{ltp:.2f} > ₹{max_price}")
        return False, 0, "PRICE_TOO_HIGH"

    # Compute raw qty
    raw_qty = per_trade_capital // ltp
    qty = int(raw_qty // lot_size * lot_size) if lot_size else int(raw_qty)

    if qty <= 0:
        logger.info(f"⛔ {instrument_token}: qty<=0 for per_trade_capital ₹{per_trade_capital}")
        return False, 0, "INSUFFICIENT_PER_TRADE_CAPITAL"

    req_cap = ltp * qty
    if req_cap <= 0:
        logger.info(f"⛔ {instrument_token}: req_cap invalid {req_cap}")
        return False, 0, "INVALID_REQ_CAP"

    active = get_active_capital(open_positions)

    if active >= max_total_capital:
        logger.info(f"⛔ {instrument_token}: capital ceiling reached {active:.2f}/{max_total_capital}")
        return False, 0, "CAPITAL_LIMIT_REACHED"
    if active + req_cap > max_total_capital:
        logger.info(f"⛔ {instrument_token}: would exceed ceiling: active {active:.2f} + need {req_cap:.2f}")
        return False, 0, "WOULD_EXCEED_CAP"

    logger.info(f"✅ {instrument_token}: capital OK active={active:.2f}, need={req_cap:.2f}, qty={qty}")
    return True, qty, "OK"
