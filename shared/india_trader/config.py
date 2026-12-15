"""Configuration loader for india-day-trader-skill."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    "paper": True,
    "require_explicit_yes": True,
    "default_exchange": "NSE",
    "broker": "fyers",
    "capital_inr": 100000.0,
    "max_risk_per_trade_pct": 1.0,
    "max_daily_loss_inr": 3000.0,
    "max_open_positions": 3,
    "mis_square_off_ist": "15:15",
    "default_mis_leverage": 5.0,
    "min_risk_reward": 2.0,
    "avoid_circuit_within_pct": 1.5,
    "block_t2t_be_gsm": True,
    "block_asm_intraday": True,
    "block_fno_ban": True,
    "ledger_path": "~/.india-trader/paper_ledger.db",
    "alerts_path": "~/.india-trader/alerts.json",
    "cache_dir": "~/.india-trader/cache",
    "brokers": {
        "fyers": {
            "client_id": "",
            "secret_key": "",
            "redirect_uri": "http://127.0.0.1:8080/callback",
            "access_token_env": "FYERS_ACCESS_TOKEN",
        },
        "angelone": {
            "api_key_env": "ANGELONE_API_KEY",
            "client_code_env": "ANGELONE_CLIENT_CODE",
            "pin_env": "ANGELONE_PIN",
            "totp_secret_env": "ANGELONE_TOTP_SECRET",
            "jwt_token_env": "ANGELONE_JWT_TOKEN",
        },
        "upstox": {
            "api_key_env": "UPSTOX_API_KEY",
            "api_secret_env": "UPSTOX_API_SECRET",
            "redirect_uri": "http://127.0.0.1:8080/callback",
            "access_token_env": "UPSTOX_ACCESS_TOKEN",
        },
        "zerodha": {
            "api_key_env": "KITE_API_KEY",
            "api_secret_env": "KITE_API_SECRET",
            "access_token_env": "KITE_ACCESS_TOKEN",
        },
        "groww": {
            "api_key_env": "GROWW_API_KEY",
            "api_secret_env": "GROWW_API_SECRET",
            "totp_secret_env": "GROWW_TOTP_SECRET",
            "access_token_env": "GROWW_ACCESS_TOKEN",
        },
        "dhan": {
            "client_id_env": "DHAN_CLIENT_ID",
            "access_token_env": "DHAN_ACCESS_TOKEN",
        },
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = val
    return merged


def resolve_config_path(explicit_path: str | Path | None = None) -> Path | None:
    """Locate the first readable active config.json file if present."""
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path).expanduser())
    env_path = os.environ.get("INDIA_TRADER_CONFIG")
    if env_path:
        candidates.append(Path(env_path).expanduser())
    candidates.extend([
        Path.cwd() / "config.json",
        Path.cwd() / "india-day-trader-skill" / "config.json",
        Path(__file__).resolve().parents[2] / "config.json",
        Path.home() / ".india-trader" / "config.json",
    ])
    for candidate in candidates:
        try:
            if candidate.is_file() and os.access(candidate, os.R_OK):
                with candidate.open("r", encoding="utf-8"):
                    pass
                return candidate
        except OSError:
            continue
    return None


def load_config(explicit_path: str | Path | None = None) -> dict[str, Any]:
    """Load configuration merged over safe paper-trading defaults."""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    path = resolve_config_path(explicit_path)
    if path is not None:
        with path.open("r", encoding="utf-8") as fh:
            user_cfg = json.load(fh)
        if isinstance(user_cfg, dict):
            cfg = _deep_merge(cfg, user_cfg)
        cfg["_config_path"] = str(path)
    else:
        cfg["_config_path"] = None
    return cfg


def expand_path(raw_path: str) -> Path:
    """Expand user home and ensure parent directories exist."""
    path = Path(raw_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_secret(cfg: dict[str, Any], broker: str, key: str) -> str:
    """Resolve a broker secret from config value or configured *_env variable."""
    broker_cfg = cfg.get("brokers", {}).get(broker, {})
    direct = broker_cfg.get(key, "")
    if direct:
        return str(direct)
    env_name = broker_cfg.get(f"{key}_env", "")
    if env_name:
        return os.environ.get(env_name, "")
    return ""
