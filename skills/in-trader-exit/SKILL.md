---
name: in-trader-exit
description: >-
  Plan stop-loss and profit target levels for NSE/BSE Cash & F&O trades using
  ATR multiples, Risk:Reward >= 2R, NSE circuit-limit clamps, MIS 15:15 IST
  auto-square-off cutoffs, and net-of-STT breakeven points.
---

# India Exit Planner (`in-trader-exit`)

Computes deterministic stop-loss and target levels *before* placing a trade, factoring in Indian brokerage/STT breakeven and exchange circuit bands.

## Steps

1. Generate the exit plan from `entry`, `atr` (or custom `stop`), `segment`, and `qty`:
   - [exit_plan.py](./scripts/exit_plan.py)
   ```bash
   python scripts/exit_plan.py --symbol SBIN --side BUY --entry 810 --atr 6.5 --segment EQ_MIS --qty 50
   ```
2. Verify `net_target_pnl_inr > 0`, `risk_reward >= 2.0`, and that `target` does not exceed the stock's upper/lower circuit limit.
3. Pass the resulting `entry`, `stop`, and `target` to `in-trader-timemachine` and `in-trader-risk`.
