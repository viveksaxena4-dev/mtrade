import logging
import os

# --- Logging ---
logger = logging.getLogger("bot")
logger.setLevel(logging.INFO)
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    logger.addHandler(_handler)

# --- Auth ---
ACCESS_TOKEN = os.getenv("ACCESS_TOKEN", "eyJ0eXAiOiJKV1QiLCJrZXlfaWQiOiJza192MS4wIiwiYWxnIjoiSFMyNTYifQ.eyJzdWIiOiIyUUM5M1YiLCJqdGkiOiI2OTQ0ZDI5YWQzOWY0NTBlZWJmOTkyODgiLCJpc011bHRpQ2xpZW50IjpmYWxzZSwiaXNQbHVzUGxhbiI6dHJ1ZSwiaWF0IjoxNzY2MTE4MDQyLCJpc3MiOiJ1ZGFwaS1nYXRld2F5LXNlcnZpY2UiLCJleHAiOjE3NjYxODE2MDB9.rL4SfZ0XViVeuIQBNnpFsR1QMr9jCw1CmPNBGDceucM")
API_KEY = os.getenv("API_KEY", "cff134c4-1a71-4afa-a14e-3fb24f6e92c2")
MOCK_TRADING = os.getenv("MOCK_TRADING", "True").lower() == "true"  # flip to False for live

# --- Risk & capital ---
MAX_PRICE = 1500
PER_TRADE_CAPITAL = 41000
MAX_TOTAL_CAPITAL = 820000
LOT_SIZE = 1

# --- Market time ---
ACTIVE_START = "09:20"
ACTIVE_END = "15:30"
RELAX_SELL_AFTER = "15:00"

# --- Charges / tick ---
BROKERAGE_FALLBACK_TOTAL = 80.0
TICK_SIZE = 0.05

# --- Exits & thresholds (base values) ---
SLIPPAGE_PCT = 0.0015
ATR_STOP_MULTIPLIER = 1.2
ESCALATING_ABS = 0.25
ESCALATING_PCT = 0.002
IMBALANCE_BULL = 0.30
IMBALANCE_BEAR = -0.30
IMBALANCE_STEP_PS = 0.50

# --- Risk Mode ---
# Options: "AGGRESSIVE", "BALANCED", "CONSERVATIVE"
RISK_MODE = "BALANCED"

# --- Exit Logic Profiles ---
EXIT_PROFILES = {
  "AGGRESSIVE": {
    "LOSS_GUARD_ADAPTIVE_MULT": 0.75,
    "LOSS_GUARD_PARTIAL_MULT": 1.0,
    "LOSS_GUARD_FULL_MULT": 1.5,
    "BREAKEVEN_TRIGGER_MULT": 1.25,
    "TRAIL_THRESHOLDS_PS": [0.25, 0.75, 1.25],
    "ADAPTIVE_FLOOR_STEP_PS": 0.25,
    "ATR_STOP_MULTIPLIER": 1.0,
    "ESCALATING_ABS": 1.0,
    "ESCALATING_PCT": 0.01,
  },
  "BALANCED": {
    "LOSS_GUARD_ADAPTIVE_MULT": 1.0,
    "LOSS_GUARD_PARTIAL_MULT": 1.25,
    "LOSS_GUARD_FULL_MULT": 2.0,
    "BREAKEVEN_TRIGGER_MULT": 1.5,
    "TRAIL_THRESHOLDS_PS": [0.50, 1.00, 1.50, 2.00, 2.50],
    "ADAPTIVE_FLOOR_STEP_PS": 0.50,
    "ATR_STOP_MULTIPLIER": 1.0,
    "ESCALATING_ABS": 1.5,
    "ESCALATING_PCT": 0.012,
  },
  "CONSERVATIVE": {
    "LOSS_GUARD_ADAPTIVE_MULT": 1.25,
    "LOSS_GUARD_PARTIAL_MULT": 1.5,
    "LOSS_GUARD_FULL_MULT": 2.5,
    "BREAKEVEN_TRIGGER_MULT": 2.0,
    "TRAIL_THRESHOLDS_PS": [1.0, 2.0, 3.0],
    "ADAPTIVE_FLOOR_STEP_PS": 0.75,
    "ATR_STOP_MULTIPLIER": 1.0,
    "ESCALATING_ABS": 2.0,
    "ESCALATING_PCT": 0.015,
  },
}

# --- Active Exit Parameters (use active_profile directly) ---
active_profile = EXIT_PROFILES[RISK_MODE]

# --- Signal filters ---
RSI_NEUTRAL_LOW = 40
RSI_NEUTRAL_HIGH = 60

# --- DB ---
DB_PATH = os.getenv("DB_PATH", "trading_log.db")

# --- API retry ---
HTTP_RETRY_ATTEMPTS = 3
HTTP_RETRY_BACKOFF = 0.75  # seconds

# --- Log active profile ---
logger.info(f"🚀 Trading bot running in {RISK_MODE} mode")


# Add these to your config.py file:

# Enhanced Buy Signal Features
ENHANCED_BUY_FEATURES = True  # Enable/disable enhanced buy signals
USE_VOLUME_CONFIRMATION = True  # Use volume confirmation for buy signals
USE_RSI_DIVERGENCE = True  # Use RSI divergence detection
MIN_VOLUME_SPIKE = 1.5  # Minimum volume spike multiplier
RSI_BULLISH_DIVERGENCE_LOOKBACK = 14  # Lookback period for RSI divergence

# Staggered Exit Configuration
USE_STAGGERED_EXIT = True  # Master switch for staggered exit
STAGGERED_EXIT_ENABLED = True  # Enable staggered exit strategy
STAGGERED_EXIT_LEVEL1_PCT = -2.0  # First exit at -2% loss
STAGGERED_EXIT_LEVEL2_PCT = -1.0  # Second exit at -1% loss (if price recovers)
