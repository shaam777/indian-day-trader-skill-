---
name: in-trader-broker
description: >-
  Manage Indian broker authentication (Zerodha Kite Connect, Groww Trading API,
  Fyers, Angel One SmartAPI, Upstox, DhanHQ), inspect paper-trading ledger
  balances and positions, and submit paper or live orders ONLY after explicit
  human "YES" confirmation.
---

# India Broker & Paper Ledger (`in-trader-broker`)

Defaults strictly to **paper trading (`paper: true`)** with Indian statutory charge accounting (`costs.py`). Never submits a live broker order without `paper: false` in `config.json` AND explicit `--confirm YES` from the user.

## Steps

1. Check broker OAuth token readiness and paper ledger status:
   - [broker.py](./scripts/broker.py)
   ```bash
   python scripts/broker.py auth-status
   python scripts/broker.py portfolio
   ```
2. Place a **paper** trade (automatically runs `evaluate_trade_risk` before execution):
   ```bash
   python scripts/broker.py order --symbol SBIN --exchange NSE --side BUY --qty 50 --order-type MARKET --product MIS --segment EQ_MIS --price 810 --stop 800 --target 830
   ```
   *(Pass `--closing-order` only when squaring off an existing open position.)*
3. **Live execution guardrail:** Requires `"paper": false` in `config.json`, `--live --confirm YES`, passing the integrated risk gate, **and** typing an interactive TTY challenge code (`YES <CODE>`) in a real terminal so non-interactive agents cannot self-approve live orders.
