"""NSE/BSE public market & regulatory data client.

Prefers stable static CSV endpoints on nsearchives.nseindia.com and surfaces
explicit NSEBlockedError when Akamai/Cloudflare blocks www.nseindia.com/api/*.
"""

from __future__ import annotations

import csv
import gzip
import http.cookiejar
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

NSE_BASE = "https://www.nseindia.com"
NSE_ARCHIVE_BASE = "https://nsearchives.nseindia.com"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Referer": "https://www.nseindia.com/",
}


class NSEBlockedError(RuntimeError):
    """Raised when www.nseindia.com returns 401/403 (Akamai/Cloudflare protection)."""


class NSEClient:
    """HTTP client with cookie warm-up and local TTL file cache."""

    def __init__(self, cache_dir: str | Path | None = None, timeout: int = 15) -> None:
        self.timeout = timeout
        self.cache_dir = Path(cache_dir or "~/.india-trader/cache").expanduser()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookie_jar))
        self._warmed = False

    def _read_response(self, resp: Any) -> bytes:
        raw = resp.read()
        if resp.headers.get("Content-Encoding", "").lower() == "gzip":
            return gzip.decompress(raw)
        return raw

    def _ensure_cookies(self) -> None:
        if self._warmed:
            return
        req = urllib.request.Request(NSE_BASE, headers=DEFAULT_HEADERS)
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                self._read_response(resp)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise NSEBlockedError(f"NSE homepage blocked automated cookie warm-up (HTTP {exc.code}).") from exc
            raise
        self._warmed = True

    def _get_bytes(self, url: str, headers: dict[str, str] | None = None, warm_nse: bool = True) -> bytes:
        if warm_nse and "www.nseindia.com" in url:
            self._ensure_cookies()
        merged = dict(DEFAULT_HEADERS)
        if headers:
            merged.update(headers)
        req = urllib.request.Request(url, headers=merged)
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                return self._read_response(resp)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403) and warm_nse and "www.nseindia.com" in url:
                self._warmed = False
                self._ensure_cookies()
                try:
                    with self.opener.open(req, timeout=self.timeout) as resp:
                        return self._read_response(resp)
                except urllib.error.HTTPError as retry_exc:
                    raise NSEBlockedError(f"NSE endpoint blocked (HTTP {retry_exc.code}): {url}") from retry_exc
            if exc.code in (401, 403):
                raise NSEBlockedError(f"NSE endpoint blocked (HTTP {exc.code}): {url}") from exc
            raise

    def get_json(
        self,
        url: str,
        cache_name: str | None = None,
        ttl_seconds: int = 300,
        warm_nse: bool = True,
    ) -> Any:
        if cache_name:
            cached = self._read_cache(cache_name, ttl_seconds)
            if cached is not None:
                return json.loads(cached)
        raw = self._get_bytes(url, warm_nse=warm_nse).decode("utf-8", errors="replace")
        parsed = json.loads(raw)
        if cache_name:
            self._write_cache(cache_name, raw)
        return parsed

    def _read_cache(self, name: str, ttl_seconds: int) -> str | None:
        path = self.cache_dir / name
        if not path.is_file():
            return None
        age = time.time() - path.stat().st_mtime
        if age <= ttl_seconds:
            return path.read_text(encoding="utf-8")
        return None

    def _write_cache(self, name: str, text: str) -> None:
        (self.cache_dir / name).write_text(text, encoding="utf-8")

    def get_equity_master(self, ttl_seconds: int = 86400) -> list[dict[str, str]]:
        """Download and parse NSE EQUITY_L.csv master list."""
        cached = self._read_cache("EQUITY_L.csv", ttl_seconds)
        if cached is None:
            url = f"{NSE_ARCHIVE_BASE}/content/equities/EQUITY_L.csv"
            cached = self._get_bytes(url, warm_nse=False).decode("utf-8", errors="replace")
            self._write_cache("EQUITY_L.csv", cached)
        reader = csv.DictReader(io.StringIO(cached))
        return [{k.strip(): (v.strip() if v else "") for k, v in row.items() if k} for row in reader]

    def get_company_name(self, symbol: str) -> str | None:
        """Resolve full company name from EQUITY_L.csv for news and search matching."""
        sym = symbol.strip().upper()
        for row in self.get_equity_master():
            if row.get("SYMBOL", "").upper() == sym:
                return row.get("NAME OF COMPANY") or None
        return None

    def get_equity_series(self, symbol: str) -> str | None:
        """Resolve NSE series (EQ, BE, BZ, SM, etc.) from EQUITY_L.csv."""
        sym = symbol.strip().upper()
        for row in self.get_equity_master():
            if row.get("SYMBOL", "").upper() == sym:
                return row.get("SERIES", "").upper() or None
        return None

    def get_index_constituents(self, index_name: str = "NIFTY 50", ttl_seconds: int = 43200) -> list[dict[str, Any]]:
        """Fetch constituents for an NSE index via nsearchives CSV (fallback to JSON API)."""
        archive_map = {
            "NIFTY 50": "ind_nifty50list.csv",
            "NIFTY 500": "ind_nifty500list.csv",
            "NIFTY BANK": "ind_niftybanklist.csv",
            "NIFTY NEXT 50": "ind_niftynext50list.csv",
            "NIFTY MIDCAP 100": "ind_niftymidcap100list.csv",
        }
        key = index_name.strip().upper()
        csv_name = archive_map.get(key)
        if csv_name:
            cached = self._read_cache(csv_name, ttl_seconds)
            if cached is None:
                url = f"{NSE_ARCHIVE_BASE}/content/indices/{csv_name}"
                cached = self._get_bytes(url, warm_nse=False).decode("utf-8", errors="replace")
                self._write_cache(csv_name, cached)
            rows = [
                {
                    "symbol": (r.get("Symbol") or "").strip().upper(),
                    "companyName": (r.get("Company Name") or "").strip(),
                    "industry": (r.get("Industry") or "").strip(),
                    "series": (r.get("Series") or "").strip(),
                }
                for r in csv.DictReader(io.StringIO(cached))
                if (r.get("Symbol") or "").strip()
            ]
            if rows:
                return rows

        encoded = urllib.parse.quote(index_name)
        safe = index_name.replace(" ", "_")
        data = self.get_json(
            f"{NSE_BASE}/api/equity-stockIndices?index={encoded}",
            cache_name=f"index_{safe}.json",
            ttl_seconds=ttl_seconds,
        )
        rows = data.get("data", []) if isinstance(data, dict) else []
        return [r for r in rows if r.get("symbol") and r.get("symbol") != index_name]

    def get_equity_quote(self, symbol: str) -> dict[str, Any]:
        """Fetch live/last NSE equity quote + trade_info (circuits, ASM/GSM, delivery %)."""
        sym = urllib.parse.quote(symbol.upper())
        quote = self.get_json(f"{NSE_BASE}/api/quote-equity?symbol={sym}")
        trade_info = self.get_json(f"{NSE_BASE}/api/quote-equity?symbol={sym}&section=trade_info")
        return {"quote": quote, "trade_info": trade_info}

    def get_fno_ban_list(self, ttl_seconds: int = 1800) -> list[str]:
        """Fetch daily NSE F&O securities under MWPL ban period."""
        cached = self._read_cache("fo_secban.csv", ttl_seconds)
        if cached is None:
            url = f"{NSE_ARCHIVE_BASE}/content/fo/fo_secban.csv"
            cached = self._get_bytes(url, warm_nse=False).decode("utf-8", errors="replace")
            self._write_cache("fo_secban.csv", cached)
        symbols: list[str] = []
        for line in cached.splitlines():
            clean = line.strip()
            if not clean or "Securities" in clean or "Ban" in clean:
                continue
            parts = [p.strip() for p in clean.split(",")]
            if len(parts) >= 2 and parts[1].isalpha():
                symbols.append(parts[1].upper())
            elif parts[0].isalnum():
                symbols.append(parts[0].upper())
        return sorted(set(symbols))

    def get_fno_lot_sizes(self, ttl_seconds: int = 43200) -> dict[str, int]:
        """Fetch NSE F&O permitted lot sizes (fo_mktlots.csv)."""
        cached = self._read_cache("fo_mktlots.csv", ttl_seconds)
        if cached is None:
            url = f"{NSE_ARCHIVE_BASE}/content/fo/fo_mktlots.csv"
            cached = self._get_bytes(url, warm_nse=False).decode("utf-8", errors="replace")
            self._write_cache("fo_mktlots.csv", cached)
        lots: dict[str, int] = {}
        reader = csv.reader(io.StringIO(cached))
        for row in reader:
            if len(row) < 3:
                continue
            sym = row[1].strip().upper()
            if not sym or sym in ("SYMBOL", "UNDERLYING"):
                continue
            for cell in row[2:]:
                val = cell.strip()
                if val.isdigit() and int(val) > 0:
                    lots[sym] = int(val)
                    break
        return lots

    def sync_holidays(self) -> dict[int, dict[str, str]]:
        """Sync official NSE trading holidays and cache by year."""
        data = self.get_json(f"{NSE_BASE}/api/holiday-master?type=trading")
        cm_rows = data.get("CM", []) if isinstance(data, dict) else []
        by_year: dict[int, dict[str, str]] = {}
        for row in cm_rows:
            raw_date = str(row.get("tradingDate", "")).strip()
            desc = str(row.get("description", "Exchange Holiday")).strip()
            if not raw_date:
                continue
            dt = datetime.strptime(raw_date, "%d-%b-%Y").date()
            by_year.setdefault(dt.year, {})[dt.isoformat()] = desc
        for year, mapping in by_year.items():
            self._write_cache(f"holidays_{year}.json", json.dumps(mapping, indent=2))
        return by_year

    def get_option_chain(self, symbol: str) -> dict[str, Any]:
        """Fetch NSE option chain JSON for an index or F&O equity."""
        sym = symbol.upper()
        endpoint = (
            f"{NSE_BASE}/api/option-chain-indices?symbol={urllib.parse.quote(sym)}"
            if sym in {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}
            else f"{NSE_BASE}/api/option-chain-equities?symbol={urllib.parse.quote(sym)}"
        )
        return self.get_json(endpoint)

    def get_corporate_announcements(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Fetch NSE equity corporate announcements (optional symbol filter)."""
        url = f"{NSE_BASE}/api/corporate-announcements?index=equities"
        if symbol:
            url += f"&symbol={urllib.parse.quote(symbol.upper())}"
        data = self.get_json(url, ttl_seconds=120)
        return data if isinstance(data, list) else []

    def get_corporate_actions(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Fetch upcoming/recent NSE corporate actions (dividends, splits, bonuses)."""
        url = f"{NSE_BASE}/api/corporates-corporateActions?index=equities"
        if symbol:
            url += f"&symbol={urllib.parse.quote(symbol.upper())}"
        data = self.get_json(url, ttl_seconds=1800)
        return data if isinstance(data, list) else []

    def get_insider_trading_pit(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Fetch SEBI PIT (Reg. 7) insider trading disclosures from NSE."""
        url = f"{NSE_BASE}/api/corporates-pit?index=equities"
        if symbol:
            url += f"&symbol={urllib.parse.quote(symbol.upper())}"
        data = self.get_json(url, ttl_seconds=600)
        return data.get("data", []) if isinstance(data, dict) else []

    def get_bulk_block_deals(self, ttl_seconds: int = 600) -> dict[str, Any]:
        """Fetch latest NSE bulk & block deals from nsearchives CSVs."""
        bulk_raw = self._read_cache("bulk.csv", ttl_seconds)
        if bulk_raw is None:
            bulk_raw = self._get_bytes(f"{NSE_ARCHIVE_BASE}/content/equities/bulk.csv", warm_nse=False).decode("utf-8", errors="replace")
            self._write_cache("bulk.csv", bulk_raw)
        block_raw = self._read_cache("block.csv", ttl_seconds)
        if block_raw is None:
            block_raw = self._get_bytes(f"{NSE_ARCHIVE_BASE}/content/equities/block.csv", warm_nse=False).decode("utf-8", errors="replace")
            self._write_cache("block.csv", block_raw)
        return {
            "BULK_DEALS_DATA": list(csv.DictReader(io.StringIO(bulk_raw))),
            "BLOCK_DEALS_DATA": list(csv.DictReader(io.StringIO(block_raw))),
            "source": "nsearchives_csv",
        }

    def get_fii_dii_activity(self) -> list[dict[str, Any]]:
        """Fetch daily provisional FII/FPI and DII trading activity from NSE."""
        data = self.get_json(f"{NSE_BASE}/api/fiidiiTradeReact", ttl_seconds=900)
        return data if isinstance(data, list) else []

    def get_financial_results(self, symbol: str) -> list[dict[str, Any]]:
        """Fetch NSE quarterly/annual financial results metadata for a company."""
        sym = urllib.parse.quote(symbol.upper())
        data = self.get_json(
            f"{NSE_BASE}/api/corporates-financial-results?index=equities&symbol={sym}",
            ttl_seconds=3600,
        )
        return data if isinstance(data, list) else []

    def get_shareholding_patterns(self, symbol: str) -> list[dict[str, Any]]:
        """Fetch NSE quarterly shareholding pattern & promoter pledge summary."""
        sym = urllib.parse.quote(symbol.upper())
        data = self.get_json(
            f"{NSE_BASE}/api/corporate-share-holdings-master?index=equities&symbol={sym}",
            ttl_seconds=3600,
        )
        return data if isinstance(data, list) else []
