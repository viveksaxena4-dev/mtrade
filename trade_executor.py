# trade_executor.py

import sqlite3
from datetime import datetime, time
import time as _t
import requests

from config import (
    DB_PATH,
    logger,
    SLIPPAGE_PCT,
    BROKERAGE_FALLBACK_TOTAL,
    HTTP_RETRY_ATTEMPTS,
    HTTP_RETRY_BACKOFF,
    ACCESS_TOKEN,
    # NEW: Add configuration for staggered exit
    USE_STAGGERED_EXIT,
    STAGGERED_EXIT_ENABLED,
)
from logger import get_open_holdings1, log_trade
from order_manager import place_order
from capital_manager import can_place_trade
from indicator_engine import calculate_indicators
from exit_conditions import (
    loss_guard,
    condition_0_stop_loss,
    condition_1_breakeven,
    condition_2_tiered_trail,
    condition_3_adaptive_floor,
    condition_4_staggered_exit,  # NEW: Import staggered exit condition
)
from risk_manager import check_escalating_exit
from analytics import estimate_expected_move, calculate_atr

BASE_URL = "https://api.upstox.com/v2"
HEADERS = {
    "Authorization": f"Bearer {ACCESS_TOKEN}",
    "Accept": "application/json"
}

def _http_get_with_retry(url, params=None, headers=None, attempts=HTTP_RETRY_ATTEMPTS, backoff=HTTP_RETRY_BACKOFF):
    last_err = None
    for i in range(attempts):
        try:
            r = requests.get(url, headers=headers, params=params, timeout=10)
            if r.status_code == 200:
                return r
            if r.status_code in (429, 500, 502, 503, 504):
                logger.warning(f"HTTP {r.status_code}: {url} attempt {i+1}/{attempts}")
            else:
                logger.warning(f"HTTP {r.status_code}: {url} non-retryable")
                return r
        except Exception as e:
            last_err = e
            logger.warning(f"HTTP error {url} attempt {i+1}/{attempts}: {e}")
        _t.sleep(backoff * (2 ** i))
    if last_err:
        logger.error(f"❌ HTTP failed after {attempts} attempts: {url} ({last_err})")
    return None

def get_brokerage_charges(instrument_token, quantity, product, transaction_type, price):
    url = f"{BASE_URL}/charges/brokerage"
    params = {
        "instrument_token": instrument_token,
        "quantity": int(quantity),
        "product": product,
        "transaction_type": transaction_type,
        "price": price
    }

    logger.debug(f"➡️ Sending GET request: {url}")
    logger.debug(f"Headers: {HEADERS}")
    logger.debug(f"Params: {params}")

    try:
        r = requests.get(url, headers=HEADERS, params=params, timeout=10)
    except Exception as e:
        logger.error(f"Request failed with exception: {e}")
        return {}

    logger.debug(f"⬅️ Response status: {r.status_code}")
    logger.debug(f"Response text: {r.text}")

    if r.status_code == 200:
        try:
            data = r.json()
            logger.debug(f"Parsed JSON: {data}")
            return data.get("data", {}).get("charges", {})
        except Exception as e:
            logger.error(f"JSON parse error: {e}")
            return {}
    else:
        logger.warning(f"❌ Charges API failed for {transaction_type}: {r.status_code} {r.text}")
        return {}

def compute_round_trip_charges(instrument_token, quantity, product, buy_price, sell_price, brokerage_fallback_total=BROKERAGE_FALLBACK_TOTAL):
    buy = get_brokerage_charges(instrument_token, quantity, product, "BUY", buy_price)
    sell = get_brokerage_charges(instrument_token, quantity, product, "SELL", sell_price)
    buy_total = float(buy.get("total") or 0.0)
    sell_total = float(sell.get("total") or 0.0)
    round_trip_total = buy_total + sell_total
    if round_trip_total <= 0.0:
        round_trip_total = float(brokerage_fallback_total)
    per_share_cost = round_trip_total / max(int(quantity or 0), 1)
    logger.info(f"💸 {instrument_token} charges BUY={buy_total:.2f} SELL={sell_total:.2f} RT={round_trip_total:.2f} PS={per_share_cost:.2f}")
    return round_trip_total, per_share_cost

def force_close_all_positions(configuration, ltp_map):
    logger.info("🕒 force-closing all open positions")
    open_positions = get_open_holdings1()
    if not open_positions:
        logger.info("✅ none open")
        return
    api_instance = None
    try:
        import upstox_client
        conf = upstox_client.Configuration()
        conf.access_token = ACCESS_TOKEN
        api_instance = upstox_client.MarketQuoteApi(upstox_client.ApiClient(conf))
    except Exception as e:
        logger.warning(f"⚠️ could not init quote API for force-close: {e}")

    for sym, action, entry_price, quantity, ref_price in open_positions:
        try:
            ltp = ltp_map.get(sym)
            if ltp is None and api_instance:
                try:
                    resp = api_instance.get_full_market_quote(str(sym), api_version="v2")
                    q = None
                    if hasattr(resp, "data") and isinstance(resp.data, dict):
                        q = resp.data.get(str(sym))
                    ltp = getattr(q, "last_price", None) if q else None
                except Exception as e:
                    logger.warning(f"⚠️ LTP fetch failed for {sym}: {e}")

            if ltp is None:
                logger.warning(f"⚠️ no LTP for {sym}, skip")
                continue

            exit_action = 'SELL' if action == 'BUY' else 'BUY'
            profit = (ltp - entry_price) * quantity if action == 'BUY' else (entry_price - ltp) * quantity
            note = f"Time exit from ref ₹{ref_price:.2f}" if ref_price is not None else "Time exit"

            _, per_share_cost = compute_round_trip_charges(sym, quantity, "I", buy_price=entry_price, sell_price=ltp)

            logger.info(f"🚪 Force exit order {sym}: action={exit_action}, qty={quantity}, ltp={ltp}")
            resp = place_order(configuration, sym, exit_action, ltp, quantity, instrument_token=sym)
            order_id = getattr(resp, "order_id", None) if resp else None

            log_trade(
                sym, exit_action, ltp, quantity, str(datetime.now()),
                round(profit, 2), note, order_id, cost_per_share=per_share_cost
            )

            try:
                with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
                    c = conn.cursor()
                    c.execute("SELECT id FROM holdings WHERE symbol=? AND status='OPEN' ORDER BY id DESC LIMIT 1", (sym,))
                    row = c.fetchone()
                    if row:
                        c.execute("""
                            UPDATE holdings SET status='CLOSED', ltp=?, exit_time=?, notes=?
                            WHERE id=?
                        """, (ltp, str(datetime.now()), note, row[0]))
                        conn.commit()
            except Exception as db_e:
                logger.error(f"❌ DB update failed for {sym}: {db_e}")

            logger.info(f"✅ time-exit {sym} @ ₹{ltp:.2f} pnl ₹{profit:.2f}")
        except Exception as e:
            logger.error(f"❌ force_close error {sym}: {e}")

def update_peak_price(symbol, ref_price):
    try:
        with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
            c = conn.cursor()
            c.execute("SELECT id FROM holdings WHERE symbol=? AND status='OPEN' ORDER BY id DESC LIMIT 1", (symbol,))
            row = c.fetchone()
            if row:
                c.execute("UPDATE holdings SET peak_price = ? WHERE id = ?", (ref_price, row[0]))
                conn.commit()
    except Exception as e:
        logger.error(f"❌ peak_price update failed for {symbol}: {e}")

def _ensure_ref_price(action, entry_price, ltp, ref_price):
    if ref_price is None:
        return entry_price
    if ltp is None:
        return ref_price
    if action == 'BUY' and ltp > ref_price:
        return ltp
    if action == 'SELL' and ltp < ref_price:
        return ltp
    return ref_price

# NEW: Function to check if position is in loss
def is_position_in_loss(action, entry_price, ltp, per_share_cost=0):
    """
    Check if position is in loss (including brokerage)
    Returns: True if in loss, False if in profit or breakeven
    """
    if ltp is None or entry_price is None:
        return False
    
    effective_cost = entry_price + per_share_cost if action == 'BUY' else entry_price - per_share_cost
    
    if action == 'BUY':
        return ltp < effective_cost
    else:  # SELL
        return ltp > effective_cost

# NEW: Function to check if should wait until 2 PM
def should_wait_until_2pm(action, entry_price, ltp, per_share_cost, entry_time=None):
    """
    Check if we should wait until 2 PM before exiting a loss position
    """
    # Check if position is in loss
    if not is_position_in_loss(action, entry_price, ltp, per_share_cost):
        return False
    
    # Get current time
    current_time = datetime.now().time()
    
    # Check if it's before 2 PM
    two_pm = time(14, 0)  # 2:00 PM
    return current_time < two_pm

def execute_buy(configuration, instrument_token, ltp, df_ind, open_positions_all, max_price,
                per_trade_capital, max_total_capital):
    from market_time import is_before_930am, is_after_3pm
    logger.info(f"🚀 Attempting BUY check {instrument_token} | LTP={ltp} | Caps: per_trade={per_trade_capital}, total={max_total_capital}, max_price={max_price}")

    if is_before_930am():
        logger.info(f"🕤 too early {instrument_token}")
        return False
    if ltp is None or ltp <= 100:
        logger.info(f"⛔ LTP {ltp if ltp is not None else 'None'} below ₹100 {instrument_token}")
        return False
    if is_after_3pm():
        logger.info(f"⏳ after 3pm {instrument_token}")
        return False

    can_trade, qty, reason = can_place_trade(
        instrument_token, ltp, open_positions_all, max_price,
        per_trade_capital=per_trade_capital, max_total_capital=max_total_capital, logger=logger
    )
    logger.info(f"🔎 capital gate {instrument_token}: can_trade={can_trade}, qty={qty}, reason={reason}")
    if not can_trade:
        logger.info(f"⛔ capital gate {instrument_token}: {reason}")
        return False

    expected_move = estimate_expected_move(df_ind)
    logger.info(f"📈 expected_move {instrument_token}: {expected_move}")
    if not expected_move or expected_move <= 1.50:
        log_trade(instrument_token, "REJECTED", ltp, 0, str(datetime.now()), None,
                  f"Expected move {expected_move if expected_move is not None else 'None'} too small")
        logger.info(f"⛔ expected move too small {instrument_token}: {expected_move}")
        return False

    try:
        qty = int(qty)
    except Exception:
        logger.warning(f"⚠️ qty not int for {instrument_token}: {qty}")
        return False

    if qty <= 0:
        logger.warning(f"⚠️ non-positive qty for {instrument_token}: {qty}")
        return False

    logger.info(f"✅ BUY allowed {instrument_token}: qty={qty} @ LTP={ltp}")
    return qty

def execute_exit(configuration, instrument_token, action, entry_price, quantity,
                 ref_price, ltp, df_ind, buy_depth, sell_depth, best_bid, best_ask,
                 state, product="I", profile=None):
    logger.info(f"🚪 Attempting EXIT {instrument_token} | action={action} | qty={quantity} | entry={entry_price} | ltp={ltp}")

    if profile is None:
        logger.warning(f"⚠️ {instrument_token} missing profile dict; using conservative defaults")
        profile = {
            "LOSS_GUARD_ADAPTIVE_MULT": 1.25,
            "LOSS_GUARD_PARTIAL_MULT": 1.5,
            "LOSS_GUARD_FULL_MULT": 2.5,
            "BREAKEVEN_TRIGGER_MULT": 2.0,
            "TRAIL_THRESHOLDS_PS": [1.0, 2.0, 3.0],
            "ADAPTIVE_FLOOR_STEP_PS": 0.75,
            "ATR_STOP_MULTIPLIER": 1.0,
            "USE_STAGGERED_EXIT": STAGGERED_EXIT_ENABLED,  # NEW: Use config
        }

    # NEW: Calculate per share cost early for loss check
    try:
        _, per_share_cost = compute_round_trip_charges(
            instrument_token, int(quantity), product, buy_price=entry_price, sell_price=ltp
        )
    except Exception as e:
        logger.warning(f"⚠️ charges fallback {instrument_token}: {e}")
        _, per_share_cost = (BROKERAGE_FALLBACK_TOTAL, BROKERAGE_FALLBACK_TOTAL / max(int(quantity or 0), 1))

    # NEW: Check if position is in loss and should wait until 2 PM
    if should_wait_until_2pm(action, entry_price, ltp, per_share_cost):
        current_time = datetime.now().time()
        two_pm = time(14, 0)
        logger.info(f"⏳ Position in loss, waiting until 2 PM before exit. Current time: {current_time}")
        
        # Check if it's after 2 PM
        if current_time >= two_pm:
            logger.info(f"✅ It's after 2 PM, proceeding with exit checks")
        else:
            logger.info(f"⏰ Still before 2 PM ({current_time}), skipping exit for now")
            return False
    
    # Ref price monotonic update
    ref_price = _ensure_ref_price(action, entry_price, ltp, ref_price)
    update_peak_price(instrument_token, ref_price)
    logger.info(f"📌 {instrument_token} ref_price updated to {ref_price}")

    try:
        with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
            c = conn.cursor()
            c.execute("SELECT id FROM holdings WHERE symbol=? AND status='OPEN' ORDER BY id DESC LIMIT 1", (instrument_token,))
            row = c.fetchone()
            if row:
                c.execute(
                    "UPDATE holdings SET ltp = ?, peak_price = ? WHERE id = ?",
                    (ltp, ref_price, row[0])
                )
                conn.commit()
    except Exception as e:
        logger.error(f"❌ holdings LTP/peak update failed {instrument_token}: {e}")

    buy_total = sum(getattr(l, "quantity", 0) for l in (buy_depth or [])[:3]) if buy_depth else 0
    sell_total = sum(getattr(l, "quantity", 0) for l in (sell_depth or [])[:3]) if sell_depth else 0
    logger.info(f"📊 depth {instrument_token}: buy_top3={buy_total}, sell_top3={sell_total}, best_bid={best_bid}, best_ask={best_ask}")

    atr_raw = calculate_atr(df_ind, period=14)
    atr_stop_mult = profile.get("ATR_STOP_MULTIPLIER", 1.0)
    atr_val = (atr_raw or 0.0) * atr_stop_mult
    logger.info(f"📐 ATR {instrument_token}: raw={atr_raw}, mult={atr_stop_mult}, val={atr_val}")

    exit_signal, exit_reason = None, None
    effective_cost = (entry_price or 0.0) + (per_share_cost or 0.0)

    # NEW: Staggered Exit Condition (works alongside others)
    if profile.get("USE_STAGGERED_EXIT", STAGGERED_EXIT_ENABLED):
        sigS, rS = condition_4_staggered_exit(
            action, entry_price, ltp, quantity, per_share_cost
        )
        logger.info(f"🎯 staggered_exit {instrument_token}: signal={sigS}, reason={rS}")
        if sigS:
            exit_signal, exit_reason = sigS, rS

    # 1. Loss Guard
    if exit_signal is None:
        sigL, rL = loss_guard(
            action, entry_price, ltp, quantity, atr_val, per_share_cost,
            profile["LOSS_GUARD_FULL_MULT"], profile["LOSS_GUARD_PARTIAL_MULT"], profile["LOSS_GUARD_ADAPTIVE_MULT"]
        )
        logger.info(f"🛡️ loss_guard {instrument_token}: signal={sigL}, reason={rL}")
        if sigL:
            exit_signal, exit_reason = sigL, rL

    # 2. Profit Guard
    if exit_signal is None and ltp is not None and (
        (action == 'BUY' and ltp >= effective_cost) or (action == 'SELL' and ltp <= effective_cost)
    ):
        sig1, r1 = condition_1_breakeven(
            action, entry_price, ltp, quantity, atr_val, per_share_cost, profile["BREAKEVEN_TRIGGER_MULT"]
        )
        logger.info(f"⚖️ breakeven {instrument_token}: signal={sig1}, reason={r1}")
        if sig1:
            exit_signal, exit_reason = sig1, r1
        else:
            sig2, r2 = condition_2_tiered_trail(
                action, entry_price, ltp, ref_price, quantity,
                thresholds_ps=profile.get("TRAIL_THRESHOLDS_PS", []), per_share_cost=per_share_cost,
                buy_depth_total=buy_total, sell_depth_total=sell_total
            )
            logger.info(f"🪜 tiered_trail {instrument_token}: signal={sig2}, reason={r2}")
            if sig2:
                exit_signal, exit_reason = sig2, r2
            else:
                sig3, r3 = condition_3_adaptive_floor(
                    action, entry_price, ltp, quantity,
                    per_share_cost=per_share_cost,
                    buy_depth_total=buy_total, sell_depth_total=sell_total,
                    step_ps=profile.get("ADAPTIVE_FLOOR_STEP_PS", 0.5)
                )
                logger.info(f"📉 adaptive_floor {instrument_token}: signal={sig3}, reason={r3}")
                if sig3:
                    exit_signal, exit_reason = sig3, r3

    # 3. Legacy Stop Loss
    if exit_signal is None:
        sig0, r0 = condition_0_stop_loss(action, entry_price, ltp, quantity,
                                         SLIPPAGE_PCT, atr_val, per_share_cost)
        logger.info(f"⛔ stop_loss {instrument_token}: signal={sig0}, reason={r0}")
        if sig0:
            exit_signal, exit_reason = sig0, r0

    # 4. Escalating Exit (profile-aware)
    if exit_signal is None:
        sigE, rE = check_escalating_exit(
            instrument_token, action, entry_price, ltp, ref_price,
            abs_band=profile.get("ESCALATING_ABS"),
            pct_band=profile.get("ESCALATING_PCT"),
            return_type="signal"
        )
        logger.info(f"📈 escalating_exit {instrument_token}: signal={sigE}, reason={rE}")
        if sigE:
            exit_signal, exit_reason = sigE, rE

    if exit_signal:
        exit_reason = exit_reason or "Exit triggered"
        exit_action = 'SELL' if action == 'BUY' else 'BUY'
        logger.info(f"🟠 placing exit order {instrument_token}: action={exit_action}, qty={int(quantity)}, ltp={ltp}, reason={exit_reason}")
        try:
            resp = place_order(configuration, instrument_token, exit_action, ltp, int(quantity), instrument_token=instrument_token)
        except Exception as e:
            logger.error(f"❌ exit order failed {instrument_token}: {e}")
            return False

        order_id = getattr(resp, "order_id", None) if resp else None
        profit = ((ltp - entry_price) if action == 'BUY' else (entry_price - ltp)) * int(quantity)

        log_trade(
            instrument_token, exit_action, ltp, int(quantity), str(datetime.now()),
            round(profit, 2), exit_reason, order_id, cost_per_share=per_share_cost
        )

        try:
            with sqlite3.connect(DB_PATH, check_same_thread=False) as conn:
                c = conn.cursor()
                c.execute("SELECT id FROM holdings WHERE symbol=? AND status='OPEN' ORDER BY id DESC LIMIT 1", (instrument_token,))
                row = c.fetchone()
                if row:
                    c.execute(
                        "UPDATE holdings SET status='CLOSED', ltp=?, exit_time=?, notes=? WHERE id=?",
                        (ltp, str(datetime.now()), exit_reason, row[0])
                    )
                    conn.commit()
        except Exception as e:
            logger.error(f"❌ holdings close update failed {instrument_token}: {e}")

        logger.info(f"✅ exit {instrument_token} @ ₹{ltp:.2f} pnl ₹{profit:.2f} reason={exit_reason}")
        return True

    logger.info(f"🟡 no exit for {instrument_token} | action={action} | ltp={ltp}")
    return False
