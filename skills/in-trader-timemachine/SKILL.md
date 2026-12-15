---
name: in-trader-timemachine
description: >-
  Run a 10,000-path Monte Carlo intraday replay on recent 5-minute NSE/BSE
  bars to estimate realistic odds of hitting target vs. stop-loss vs. 15:15 IST
  MIS auto-square-off, net of Indian STT, stamp duty, brokerage, and GST.
---

# India Time Machine (`in-trader-timemachine`)

Simulates your planned entry, stop, and target across 10,000 bootstrapped intraday return paths before risking real capital.

## Steps

1. Run the Time Machine simulation for your planned trade (same-day intraday returns only, excluding overnight gaps, with default 2 bps per-leg slippage):
   - [timemachine.py](./scripts/timemachine.py)
   ```bash
   python scripts/timemachine.py --symbol SBIN --side BUY --entry 810 --stop 800 --target 830 --qty 50 --segment EQ_MIS --slippage-bps 2.0
   ```
2. Inspect `prob_target_pct`, `prob_stop_pct`, `prob_mis_cutoff_exit_pct`, and `expected_net_pnl_inr`.
3. Only proceed to `in-trader-risk` when `positive_expectancy` is `true` and odds justify the trade.
