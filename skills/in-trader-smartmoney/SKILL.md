---
name: in-trader-smartmoney
description: >-
  Track Indian institutional and insider disclosures: SEBI PIT (Prohibition of
  Insider Trading) promoter/director buys and sells, NSE Bulk & Block Deals,
  and daily FII/DII net cash flows (the Indian equivalent of trader-pelosi).
---

# India Smart-Money & Insider Tracker (`in-trader-smartmoney`)

Monitors official SEBI/NSE smart-money disclosures because Indian politicians do not file real-time stock trade disclosures.

## Steps

1. Pull latest SEBI PIT insider filings, Bulk/Block deals, and FII/DII activity:
   - [smartmoney.py](./scripts/smartmoney.py)
   ```bash
   python scripts/smartmoney.py --limit 15
   ```
   Or filter PIT insider deals for a specific ticker:
   ```bash
   python scripts/smartmoney.py --symbol RELIANCE --limit 10
   ```
2. Watch for clustered promoter open-market buys, large institutional block deals, or sudden FII/DII net flow shifts.
