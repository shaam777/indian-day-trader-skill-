---
name: in-trader-budget
description: >-
  Calculate INR position sizing for NSE/BSE Cash Equities (MIS/CNC) and F&O
  (Futures/Options) respecting account capital, max risk % per trade, MIS
  margin multipliers, and NSE F&O lot-size rounding.
---

# India Budget & Position Sizer (`in-trader-budget`)

Sizes every trade in INR (`₹`) and rounds F&O quantities strictly to NSE/BSE lot multiples.

## Steps

1. Calculate position size for a planned entry and stop-loss:
   - [budget.py](./scripts/budget.py)
   ```bash
   python scripts/budget.py --symbol SBIN --entry 810 --stop 800 --segment EQ_MIS
   ```
   For F&O (auto-fetches NSE lot size or accepts `--lot-size`):
   ```bash
   python scripts/budget.py --symbol NIFTY --entry 240 --stop 200 --segment OPT --lot-size 75
   ```
2. Verify `qty > 0`, `actual_risk_inr <= max_risk_inr`, and `margin_required_inr` fits available capital.
