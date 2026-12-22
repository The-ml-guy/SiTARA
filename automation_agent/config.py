"""Standalone agent. No dotenv loading or API keys."""
import os
from decimal import Decimal
from pathlib import Path

PROFILE = Path(r"C:\chromium-automation-profile")
MODEL = "gemini-3.1-flash-lite"
MAX_OUTPUT = 512
RETRIES = 2
LEDGER = Path.home() / ".sitara-agent" / "daily.sqlite3"
# Integer nano-USD per token, including reasoning in the output rate.
INPUT_RATE, OUTPUT_RATE = 250, 1500
LIMIT = int(Decimal(os.getenv("SITARA_DAILY_USD", "0.50")) * 10**9)
if LIMIT < 0:
    raise ValueError("SITARA_DAILY_USD cannot be negative")
