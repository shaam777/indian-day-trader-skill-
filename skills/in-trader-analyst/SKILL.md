---
name: in-trader-analyst
description: >-
  Fetch and summarize NSE/BSE quarterly & annual financial results,
  shareholding patterns (promoter, FII, DII, promoter pledge), and upcoming
  corporate actions (dividends, splits, bonuses, rights) before trading.
---

# India Fundamentals & Filings Analyst (`in-trader-analyst`)

Replaces US SEC EDGAR parsing (`10-K`, `10-Q`) with NSE/BSE corporate financial results, shareholding patterns, and corporate actions.

## Steps

1. Fetch financial results, shareholding, and corporate actions for a symbol:
   - [analyst.py](./scripts/analyst.py)
   ```bash
   python scripts/analyst.py --symbol TCS --limit 5
   ```
2. Check for upcoming ex-dates (splits, bonuses, dividends), promoter pledge changes, or recent earnings surprises before holding overnight (`CNC`) or trading intraday.
