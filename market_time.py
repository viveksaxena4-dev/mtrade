#market_time.py

from datetime import datetime, time
from config import logger, ACTIVE_START, ACTIVE_END

def is_market_open():
    start = datetime.strptime(ACTIVE_START, "%H:%M").time()
    end = datetime.strptime(ACTIVE_END, "%H:%M").time()
    now = datetime.now().time()
    return start <= now <= end

def is_before_930am():
    return datetime.now().time() < time(9, 30)

def is_after_3pm():
    return datetime.now().time() >= time(15, 0)

def wait_until_market_opens(logger_ref=logger):
    while not is_market_open():
        logger_ref.info("⏳ waiting market open...")
        import time as _t; _t.sleep(5)
