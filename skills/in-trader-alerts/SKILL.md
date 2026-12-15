---
name: in-trader-alerts
description: >-
  Manage price alerts (above/below target or stop-loss), check IST NSE/BSE
  market session status (09:00 pre-open, 09:15-15:30 continuous, 15:15 MIS
  auto-square-off), and evaluate triggered alerts against live quotes.
---

# India Alerts & IST Market Clock (`in-trader-alerts`)

Tracks watchlist price triggers and Indian market session timing (including NSE holidays and MIS auto-square-off countdown).

## Steps

1. Check current IST market session status:
   - [alerts.py](./scripts/alerts.py)
   ```bash
   python scripts/alerts.py status
   ```
2. Add a price alert:
   ```bash
   python scripts/alerts.py add --symbol SBIN --direction ABOVE --price 825 --note "ORB breakout"
   ```
3. Check active alerts against live quotes (`check` or `list`):
   ```bash
   python scripts/alerts.py check
   ```
