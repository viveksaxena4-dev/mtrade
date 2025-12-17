# risk_manager.py

from config import logger

def check_escalating_exit(symbol, action, entry_price, current_price, ref_price,
                          abs_band=None, pct_band=None, return_type="signal"):
    """
    Escalating exit trail from ref_price (peak/trough).
    - abs_band: absolute rupee band (per-stock profile)
    - pct_band: percentage band of ref_price (per-stock profile)
    If both provided, uses max(abs_band, pct_band * ref_price).
    """
    try:
        ref = float(ref_price if ref_price is not None else entry_price)
        ltp = float(current_price)
        ent = float(entry_price)
    except Exception:
        return (None, "Invalid prices") if return_type == "signal" else (False, "Invalid prices")

    profit = (ltp - ent) if action == 'BUY' else (ent - ltp)
    if profit <= 0:
        reason = "No profit to trail"
        return (None, reason) if return_type == "signal" else (False, reason)

    abs_band = float(abs_band) if abs_band is not None else 0.0
    pct_band = float(pct_band) if pct_band is not None else 0.0

    drop_trigger = max(abs_band, round(ref * pct_band, 2))
    trail = (ref - drop_trigger) if action == 'BUY' else (ref + drop_trigger)
    triggered = (action == 'BUY' and ltp < trail) or (action == 'SELL' and ltp > trail)

    reason = f"{symbol} LTP ₹{ltp:.2f} {'<' if action=='BUY' else '>'} trail ₹{trail:.2f} (ref ₹{ref:.2f}, band ₹{drop_trigger:.2f})"
    logger.debug(f"Escalating: sym={symbol} act={action} ref={ref:.2f} ltp={ltp:.2f} band={drop_trigger:.2f}")

    if return_type == "signal":
        return ('TRAIL_PROFIT_EXIT', reason) if triggered else (None, None)
    else:
        return (True, reason) if triggered else (False, None)
