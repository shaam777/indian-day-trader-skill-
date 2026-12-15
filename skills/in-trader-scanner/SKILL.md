---
name: in-trader-scanner
description: >-
  Scan NSE/BSE cash equities (NIFTY 50, NIFTY 500, or custom symbols) and
  index F&O underlyings for intraday setups such as Opening Range Breakout,
  VWAP reclaim, relative volume spikes, and RSI momentum while filtering
  F&O-banned, T2T/BE, and circuit-locked stocks.
---

# India Market Scanner (`in-trader-scanner`)

Screens Indian equities and F&O underlyings using NSE index lists, F&O ban list, and intraday OHLCV data (from your configured Indian broker API or Yahoo Finance `.NS`/`.BO` fallback).

## Steps

1. Run the scanner for a universe (`NIFTY 50`, `NIFTY BANK`, or explicit `--symbols`):
   - [scan.py](./scripts/scan.py)
   ```bash
   python scripts/scan.py --index "NIFTY 50" --interval 5m --limit 10
   ```
   Or scan specific stocks / F&O names:
   ```bash
   python scripts/scan.py --symbols RELIANCE,TCS,HDFCBANK,INFY,SBIN --interval 5m
   ```
2. Verify each candidate's `in_fno_ban` is `false` and `setup` signals align with volume (`rel_vol >= 1.2`).
3. Pass shortlisted symbols to `in-trader-news` and `in-trader-entry` before sizing any position.
