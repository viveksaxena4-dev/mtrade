# exit_conditions.py

from config import (
    logger, BROKERAGE_FALLBACK_TOTAL, TICK_SIZE,
    IMBALANCE_BULL, IMBALANCE_BEAR, IMBALANCE_STEP_PS,
    # NEW: Add staggered exit configuration
    USE_STAGGERED_EXIT,
    STAGGERED_EXIT_ENABLED,
    STAGGERED_EXIT_LEVEL1_PCT,  # Default: -2%
    STAGGERED_EXIT_LEVEL2_PCT,  # Default: -1%
)

def align_tick(x, tick=TICK_SIZE):
    try:
        return round(round(x / tick) * tick, 2)
    except Exception:
        return round(x, 2)

def per_share_cost_from_total(quantity: int, brokerage_total: float = BROKERAGE_FALLBACK_TOTAL) -> float:
    return brokerage_total / max(quantity, 1)

def compute_imbalance(buy_depth_total: int, sell_depth_total: int) -> float:
    total = (buy_depth_total or 0) + (sell_depth_total or 0)
    if total <= 0:
        return 0.0
    return ((buy_depth_total or 0) - (sell_depth_total or 0)) / total

def modify_buffer_with_imbalance(buffer: float, per_share_cost: float, imbalance: float,
                                 bull_thresh: float = IMBALANCE_BULL, bear_thresh: float = IMBALANCE_BEAR,
                                 step: float = IMBALANCE_STEP_PS) -> float:
    if imbalance > bull_thresh:
        buffer = buffer + step
    elif imbalance < bear_thresh:
        buffer = max(buffer - step, max(per_share_cost, TICK_SIZE))
    return align_tick(buffer)

def loss_guard(action, entry_price, ltp, quantity, atr_value, per_share_cost,
              full_mult, partial_mult, adaptive_mult):
    if action != 'BUY':
        return None, None
    effective_cost = (entry_price or 0.0) + (per_share_cost or 0.0)
    if ltp is None or ltp >= effective_cost:
        return None, None
    loss_ps = (entry_price - ltp) + per_share_cost
    if loss_ps >= full_mult * atr_value:
        return 'EXIT_FULL', f"Loss {loss_ps:.2f} ≥ {full_mult} ATR"
    elif loss_ps >= partial_mult * atr_value:
        return 'EXIT_PARTIAL', f"Loss {loss_ps:.2f} ≥ {partial_mult} ATR"
    elif loss_ps >= adaptive_mult * atr_value:
        return 'EXIT_ADAPTIVE', f"Loss {loss_ps:.2f} ≥ {adaptive_mult} ATR"
    return None, None

# NEW: Staggered Exit Condition for adaptive parroving
def condition_4_staggered_exit(action, entry_price, ltp, quantity, per_share_cost,
                               level1_pct=STAGGERED_EXIT_LEVEL1_PCT,
                               level2_pct=STAGGERED_EXIT_LEVEL2_PCT):
    """
    Adaptive parroving exit strategy:
    1. First exit at level1_pct below entry (e.g., -2%)
    2. Second exit at level2_pct below entry (e.g., -1%)
    
    Only triggers for loss positions.
    """
    if not STAGGERED_EXIT_ENABLED:
        return None, None
    
    if ltp is None or entry_price is None:
        return None, None
    
    # Calculate effective cost (entry + brokerage)
    effective_cost = entry_price + per_share_cost if action == 'BUY' else entry_price - per_share_cost
    
    # Only apply to loss positions
    if action == 'BUY' and ltp >= effective_cost:
        return None, None
    if action == 'SELL' and ltp <= effective_cost:
        return None, None
    
    # Calculate loss percentage
    if action == 'BUY':
        loss_pct = (entry_price - ltp) / entry_price * 100
    else:  # SELL
        loss_pct = (ltp - entry_price) / entry_price * 100
    
    logger.debug(f"📊 Staggered exit check: loss={loss_pct:.2f}%, level1={level1_pct}%, level2={level2_pct}%")
    
    # Check for level 2 exit (closer to entry, e.g., -1%)
    if loss_pct <= level2_pct:
        return 'STAGGERED_EXIT_L2', f"Loss reduced to {loss_pct:.2f}% ≤ {level2_pct}% (adaptive parroving)"
    
    # Check for level 1 exit (further from entry, e.g., -2%)
    elif loss_pct <= level1_pct:
        return 'STAGGERED_EXIT_L1', f"Loss at {loss_pct:.2f}% ≤ {level1_pct}% (adaptive parroving)"
    
    return None, None

def condition_0_stop_loss(action, entry_price, ltp, quantity, slippage_pct, atr_value, per_share_cost=None):
    if ltp is None or entry_price is None:
        return None, None
    base_price = entry_price
    raw_slip = base_price * slippage_pct
    cap = 1.5 * (atr_value or 0.0)
    slippage_buffer = round(min(raw_slip, cap), 2)

    simulated_exit = round(ltp - slippage_buffer, 2) if action == 'BUY' else round(ltp + slippage_buffer, 2)
    stop_ps = round(atr_value or 0.0, 2)
    brokerage_ps = per_share_cost if per_share_cost is not None else per_share_cost_from_total(quantity)
    effective_stop = stop_ps + brokerage_ps
    if action == 'BUY' and simulated_exit <= entry_price - effective_stop:
        return 'STOP_EXIT', f"Stop: {simulated_exit:.2f} ≤ {entry_price - effective_stop:.2f}"
    if action == 'SELL' and simulated_exit >= entry_price + effective_stop:
        return 'STOP_EXIT', f"Stop: {simulated_exit:.2f} ≥ {entry_price + effective_stop:.2f}"
    return None, None

def condition_1_breakeven(action, entry_price, ltp, quantity, stop_ps, per_share_cost, breakeven_mult):
    brokerage_ps = per_share_cost if per_share_cost is not None else per_share_cost_from_total(quantity)
    dynamic_sl = None
    if action == 'BUY' and ltp is not None and ltp >= entry_price + breakeven_mult * stop_ps:
        dynamic_sl = entry_price + brokerage_ps
    elif action == 'SELL' and ltp is not None and ltp <= entry_price - breakeven_mult * stop_ps:
        dynamic_sl = entry_price - brokerage_ps
    if dynamic_sl is not None:
        if action == 'BUY' and ltp <= dynamic_sl:
            return 'BREAKEVEN_EXIT', f"Back to breakeven {dynamic_sl:.2f}"
        if action == 'SELL' and ltp >= dynamic_sl:
            return 'BREAKEVEN_EXIT', f"Back to breakeven {dynamic_sl:.2f}"
    return None, None

def condition_2_tiered_trail(action, entry_price, ltp, ref_price, quantity,
                             thresholds_ps, per_share_cost,
                             buy_depth_total=None, sell_depth_total=None):
    if ref_price is None or ltp is None or not thresholds_ps:
        return None, None
    profit_ps = (ltp - entry_price) if action == 'BUY' else (entry_price - ltp)
    net_ps = profit_ps - per_share_cost
    tier_idx = None; buffer_ps = None
    for i, thr in enumerate(thresholds_ps or []):
        if i < len(thresholds_ps) - 1 and thresholds_ps[i] <= net_ps < thresholds_ps[i+1]:
            buffer_ps = thresholds_ps[i]; tier_idx = i; break
        if i == len(thresholds_ps) - 1 and net_ps >= thresholds_ps[i]:
            buffer_ps = thresholds_ps[i]; tier_idx = i
    if buffer_ps is None:
        return None, None
    imbalance = compute_imbalance(buy_depth_total or 0, sell_depth_total or 0)
    buffer_mod = modify_buffer_with_imbalance(buffer_ps, per_share_cost, imbalance)
    if action == 'BUY' and ltp <= ref_price - buffer_mod:
        return 'TRAIL_EXIT', f"C2 buffer {buffer_mod:.2f} tier:{tier_idx} from peak {ref_price:.2f}"
    if action == 'SELL' and ltp >= ref_price + buffer_mod:
        return 'TRAIL_EXIT', f"C2 buffer {buffer_mod:.2f} tier:{tier_idx} from trough {ref_price:.2f}"
    return None, None

def condition_3_adaptive_floor(action, entry_price, ltp, quantity,
                               per_share_cost,
                               buy_depth_total=None, sell_depth_total=None,
                               step_ps=0.5):
    if ltp is None or entry_price is None:
        return None, None
    profit_ps = (ltp - entry_price) if action == 'BUY' else (entry_price - ltp)
    net_ps = profit_ps - per_share_cost
    imbalance = compute_imbalance(buy_depth_total or 0, sell_depth_total or 0)
    base_floor = max(per_share_cost, TICK_SIZE)
    floor_ps = modify_buffer_with_imbalance(base_floor, per_share_cost, imbalance, step=step_ps)
    floor_ps = max(floor_ps, base_floor)
    if action == 'BUY':
        floor_price = entry_price + floor_ps
        if ltp < floor_price:
            return 'FLOOR_EXIT', f"C3 floor {floor_price:.2f} ps:{floor_ps:.2f} net:{net_ps:.2f}"
    else:
        floor_price = entry_price - floor_ps
        if ltp > floor_price:
            return 'FLOOR_EXIT', f"C3 floor {floor_price:.2f} ps:{floor_ps:.2f} net:{net_ps:.2f}"
    return None, None
