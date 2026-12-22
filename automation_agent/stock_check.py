import math
import re


def check_stock(ticker):
    import yfinance as yf

    symbol = ticker.strip().upper()
    if not re.fullmatch(r"[A-Z0-9&-]{1,32}(?:\.NS)?", symbol):
        raise ValueError("Expected an NSE symbol such as LTF.NS")
    symbol = symbol if symbol.endswith(".NS") else symbol + ".NS"
    stock = yf.Ticker(symbol)
    bars = stock.history(period="5d", interval="1d", auto_adjust=False, timeout=12).dropna(subset=["Close"])
    if bars.empty:
        raise RuntimeError(f"No recent price data for {symbol}")
    last = bars.iloc[-1]
    result = dict(ticker=symbol, trading_date=str(bars.index[-1].date()),
                  source="Yahoo Finance, daily bars", close_inr=float(last.Close),
                  volume=int(last.Volume) if math.isfinite(last.Volume) else None)
    try:
        info = stock.get_info()
    except Exception:
        info = {}
    for field in ("marketCap", "trailingPE", "trailingEps", "priceToBook"):
        value = info.get(field)
        result[field] = value if isinstance(value, (int, float)) and math.isfinite(value) else None
    return result


def summarize(data):
    import json
    from .llm_client import ask
    return ask("Summarize these dated NSE figures in two sentences. Skip missing data. "
               "Do not speculate, give advice or invent news. " + json.dumps(data, allow_nan=False))
