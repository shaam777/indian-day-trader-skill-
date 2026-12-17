"""Pure-Python technical indicators for NSE/BSE OHLCV candle series."""

from __future__ import annotations

from typing import Sequence


def sma(values: Sequence[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    running = sum(values[:period])
    out[period - 1] = running / period
    for i in range(period, len(values)):
        running += values[i] - values[i - period]
        out[i] = running / period
    return out


def ema(values: Sequence[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    k = 2.0 / (period + 1)
    prev = sum(values[:period]) / period
    out[period - 1] = prev
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1.0 - k)
        out[i] = prev
    return out


def rsi(closes: Sequence[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, len(closes)):
        delta = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(delta, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-delta, 0.0)) / period
        out[i] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    return out


def atr(candles: Sequence[dict], period: int = 14) -> list[float | None]:
    """Compute Wilder ATR from list of {high, low, close} dicts."""
    out: list[float | None] = [None] * len(candles)
    if len(candles) <= period:
        return out
    trs: list[float] = [candles[0]["high"] - candles[0]["low"]]
    for i in range(1, len(candles)):
        h = candles[i]["high"]
        low_px = candles[i]["low"]
        pc = candles[i - 1]["close"]
        trs.append(max(h - low_px, abs(h - pc), abs(low_px - pc)))
    val = sum(trs[1 : period + 1]) / period
    out[period] = val
    for i in range(period + 1, len(candles)):
        val = (val * (period - 1) + trs[i]) / period
        out[i] = val
    return out


def intraday_vwap(candles: Sequence[dict]) -> list[float | None]:
    """Compute cumulative session VWAP using typical price * volume."""
    out: list[float | None] = []
    cum_pv = 0.0
    cum_vol = 0.0
    last_day: str | None = None
    for bar in candles:
        ts = str(bar.get("timestamp", ""))
        day_key = ts[:10] if len(ts) >= 10 else None
        if day_key and last_day and day_key != last_day:
            cum_pv = 0.0
            cum_vol = 0.0
        last_day = day_key
        tp = (bar["high"] + bar["low"] + bar["close"]) / 3.0
        vol = float(bar.get("volume", 0) or 0)
        cum_pv += tp * vol
        cum_vol += vol
        out.append(cum_pv / cum_vol if cum_vol > 0 else bar["close"])
    return out


def opening_range(candles: Sequence[dict], num_bars: int = 3) -> dict[str, float] | None:
    """Compute Opening Range High/Low/Midpoint from the first N bars of a session."""
    if len(candles) < num_bars or num_bars <= 0:
        return None
    window = candles[:num_bars]
    high = max(b["high"] for b in window)
    low = min(b["low"] for b in window)
    return {
        "or_high": round(high, 4),
        "or_low": round(low, 4),
        "or_mid": round((high + low) / 2.0, 4),
        "or_width_pct": round(((high - low) / low) * 100.0, 4) if low > 0 else 0.0,
    }


def relative_volume(candles: Sequence[dict], lookback: int = 20) -> float | None:
    """Compare latest completed bar volume against prior non-zero lookback-bar average."""
    if len(candles) < 2:
        return None
    end_idx = len(candles) - 1
    if float(candles[end_idx].get("volume", 0) or 0) == 0 and len(candles) >= 3:
        end_idx -= 1  # Skip currently forming bar if exchange/Yahoo feed reports 0 volume
    latest = float(candles[end_idx].get("volume", 0) or 0)
    prior_slice = candles[max(0, end_idx - lookback) : end_idx]
    prior = [float(b.get("volume", 0) or 0) for b in prior_slice if float(b.get("volume", 0) or 0) > 0]
    avg = sum(prior) / len(prior) if prior else 0.0
    return round(latest / avg, 3) if avg > 0 else None
