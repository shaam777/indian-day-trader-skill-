---
name: in-trader-entry
description: >-
  Evaluate bar-by-bar intraday triggers on NSE/BSE cash equities or F&O
  instruments using Opening Range Breakout (ORB), VWAP, EMA 9/21, RSI,
  relative volume, and IST session timing.
---

# India Entry Timer (`in-trader-entry`)

Evaluates intraday candle structure and IST session windows to verify whether a symbol's entry trigger has fired cleanly.

## Steps

1. Check current market window and technical entry state:
   - [entry.py](./scripts/entry.py)
   ```bash
   python scripts/entry.py --symbol SBIN --side BUY --interval 5m --orb-bars 3
   ```
2. Confirm:
   - `market_status.can_place_new_mis` is `true` (between 09:15 and 15:15 IST for MIS).
   - `trigger_ready` is `true` (price above/below VWAP and Opening Range or EMA9 > EMA21 alignment).
3. Hand off `entry_price` and `atr_14` to `in-trader-exit` to plot stop-loss and target before sizing.
