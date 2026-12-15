---
name: in-trader-news
description: >-
  Monitor official NSE corporate announcements (board meetings, order wins,
  results, credit ratings) and Indian financial news RSS feeds (Economic Times,
  Moneycontrol, Livemint) for breaking catalysts on tracked NSE/BSE tickers.
---

# India Catalyst & News Monitor (`in-trader-news`)

Fetches official NSE exchange filings/announcements and Indian business news RSS headlines for a symbol or watchlist.

## Steps

1. Query exchange announcements and RSS news:
   - [news.py](./scripts/news.py)
   ```bash
   python scripts/news.py --symbol RELIANCE --limit 10
   ```
   Or scan broader market headlines with keywords:
   ```bash
   python scripts/news.py --keywords "RBI,Nifty,order win,results"
   ```
2. Check for binary event risk (upcoming board meeting, AGM, earnings release, regulatory penalty) before opening intraday positions.
