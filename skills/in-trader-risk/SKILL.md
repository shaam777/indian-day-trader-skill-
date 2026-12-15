---
name: in-trader-risk
description: >-
  Run pre-trade Indian exchange and account risk checks before routing any
  paper or live order: enforces daily loss cap, max open positions, F&O ban
  list (MWPL), BE/GSM/ASM intraday restrictions, circuit-limit proximity,
  lot sizes, and post-STT Risk:Reward >= 2R.
---

# India Risk Gatekeeper (`in-trader-risk`)

Acts as a hard compliance and risk gatekeeper before `in-trader-broker` can submit any order.

## Steps

1. Validate a proposed trade against Indian exchange & account rules:
   - [risk_check.py](./scripts/risk_check.py)
   ```bash
   python scripts/risk_check.py --symbol SBIN --segment EQ_MIS --product MIS --side BUY --qty 50 --entry 810 --stop 800 --target 830
   ```
2. Pass `--skip-nse` only for offline unit testing; normally it queries live NSE quote/trade-info (series, ASM/GSM, circuits) and the daily F&O ban list.
3. Only proceed to `in-trader-broker` if `"approved": true`.
