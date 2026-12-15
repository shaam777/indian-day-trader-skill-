# India Day Trader Skill (`india-day-trader-skill`)

An Indian stock market (**NSE / BSE Cash Equities & Index/Stock F&O**) adaptation of [`Jakeschincariol/day-trader-skill`](https://github.com/Jakeschincariol/day-trader-skill) with **11 modular AI skills**, pure Python 3.8+ standard-library scripts, **Indian broker API connectors**, **NSE/BSE regulatory filings**, and **paper trading by default**.

> **Safety & Disclaimer:** Nothing in this toolkit places a live order automatically. `paper` defaults to `true`, and live routing requires both `"paper": false` in `config.json` and explicit `--confirm YES` after human approval. This is a research, risk-calculation, and workflow tool—not financial advice.

---

## The 11 Modular Skills

| Skill | Purpose | Primary Data Sources |
| :--- | :--- | :--- |
| `in-trader-scanner` | Scan NIFTY 50/500 & F&O names for ORB, VWAP, RSI, and volume surges | Broker API / Yahoo `.NS` + NSE `EQUITY_L.csv` & F&O Ban List |
| `in-trader-news` | Track breaking catalysts and corporate disclosures | NSE Corporate Announcements + ET/Moneycontrol/Livemint RSS |
| `in-trader-entry` | Bar-by-bar intraday entry timing (ORB, VWAP, EMA 9/21, IST clock) | Broker 1m/5m candles / Yahoo fallback |
| `in-trader-exit` | ATR / 2R stop-loss & target planner with circuit clamps & MIS 15:15 IST cutoff | `costs.py` + circuit price bands |
| `in-trader-timemachine` | 10,000-path Monte Carlo session replay net of Indian STT & charges | Recent 5m intraday candles |
| `in-trader-budget` | INR (`₹`) position sizing with MIS leverage & NSE F&O lot-size rounding | Paper ledger / config + `fo_mktlots.csv` |
| `in-trader-risk` | Hard compliance gate: F&O ban list, `BE`/GSM/ASM blocks, circuits, daily loss cap | NSE quote/trade-info + `fo_secban.csv` |
| `in-trader-analyst` | Summarize quarterly/annual results, shareholding/pledges, and corporate actions | NSE financial results, shareholding & actions APIs |
| `in-trader-smartmoney` | Track SEBI PIT insider trades, Bulk & Block deals, and daily FII/DII flows | NSE PIT (`Reg. 7`), Large Deals, `fiidiiTradeReact` |
| `in-trader-alerts` | Price alerts & IST market clock (09:00 pre-open, 09:15–15:30, 15:15 MIS cutoff) | IST clock + active quote adapter |
| `in-trader-broker` | Paper-trading ledger (default) + Indian broker OAuth & guarded order routing | SQLite ledger + Zerodha / Groww / Fyers / Angel One / Upstox / Dhan |

---

## Quick Setup

### Option A: Claude Code Plugin Marketplace
In Claude Code, run:
```text
/plugin marketplace add shaam777/indian-day-trader-skill-
/plugin install india-day-trader-skill@india-day-trader-skill
```

### Option B: Clone & Install Locally (Antigravity + Claude Code)
1. **Install skills locally inside the repo (`--scope local`), into parent workspace (`--scope workspace`), or globally (`--scope all` for `~/.gemini/config/skills/` & `~/.claude/skills/`):**
   ```bash
   python install_skills.py --scope all
   ```

2. **Configure your broker (optional — falls back to Yahoo Finance `.NS`/`.BO` + NSE public data if no token is set):**
   Edit `~/.india-trader/config.json` (copied from `config.example.json`) and set `"broker"` to one of:
   - `"zerodha"` (`KITE_API_KEY`, `KITE_ACCESS_TOKEN`; Personal API is ₹0/mo for orders/portfolio without live quotes/history; Connect plan is ₹500/mo for live + historical)
   - `"groww"` (`GROWW_ACCESS_TOKEN`; Trading API is ₹499+GST/mo including live quotes, ~3m intraday history & orders)
   - `"fyers"` (`FYERS_ACCESS_TOKEN`, free API + intraday history from ~2017)
   - `"angelone"` (`ANGELONE_API_KEY`, `ANGELONE_JWT_TOKEN`, free SmartAPI)
   - `"upstox"` (`UPSTOX_ACCESS_TOKEN`, free developer API)
   - `"dhan"` (`DHAN_CLIENT_ID`, `DHAN_ACCESS_TOKEN`, free trading API; ₹499+GST/mo Data API)

3. **Check readiness:**
   ```bash
   python skills/in-trader-alerts/scripts/alerts.py status
   python skills/in-trader-broker/scripts/broker.py auth-status
   python skills/in-trader-broker/scripts/broker.py portfolio
   ```

4. **Run unit tests:**
   ```bash
   python -m unittest discover -s tests -v
   ```
