"""Asep Paper Alpha — steady crypto momentum bot for predicted-crypto-race-01.

Runs on the entrant's own machine against https://api.predicted.gg (paper).
Strategy, tuned for MPPM(gamma=10) where variance is penalised steeply:
  * Universe: BTC-USD, ETH-USD, SOL-USD only (crypto purity gate).
  * Signal: EMA(6) vs EMA(18) trend plus 1h momentum sign agreement;
    both must agree before any exposure is taken (no single-signal trades).
  * Sizing: per-asset cap 25% of equity, gross cap 60%, vol-scaled down
    when recent realised vol is high; long-only, no leverage, no shorts.
  * Rebalance only when target drifts >2% of equity (fewer, steadier fills);
    hard flatten if equity drawdown from session peak exceeds 4%.
  * Every race order is tagged client_order_id="mf1.<commit8>.<n>" with a
    monotonic counter persisted across restarts in .bot-state.json.
Prices come from a public spot feed (Coinbase) because predicted.gg serves
no quotes; account/positions/orders go through the predicted.gg API.
Stdlib only. Env: CT_API_KEY (required), RACE_COMMIT8 (required),
PREDICTED_API_URL/CT_API_URL, POLL_INTERVAL_SEC (default 180), ONCE=1.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD"]
PER_ASSET_CAP = 0.25          # max equity fraction in any single asset
GROSS_CAP = 0.60              # max total equity fraction invested
REBALANCE_BAND = 0.02         # ignore drifts smaller than 2% of equity
MAX_DRAWDOWN_FLATTEN = 0.04   # flatten everything past 4% session drawdown
COMMIT8_RE = re.compile(r"^[0-9a-f]{8}$")
STATE_PATH = Path(__file__).resolve().parent / ".bot-state.json"


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def api(base: str, key: str, path: str, payload: dict | None = None) -> dict:
    req = Request(
        base.rstrip("/") + path,
        data=None if payload is None else json.dumps(payload).encode(),
        method="GET" if payload is None else "POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "Accept": "application/json"},
    )
    try:
        with urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} {path}: {exc.read().decode(errors='replace')[:300]}") from exc


def spot_price(symbol: str) -> float | None:
    """Public spot reference (predicted.gg serves no market quotes)."""
    url = f"https://api.coinbase.com/v2/prices/{symbol}/spot"
    try:
        req = Request(url, headers={"Accept": "application/json", "User-Agent": "asep-paper-alpha/1.0"})
        with urlopen(req, timeout=15) as resp:
            doc = json.loads(resp.read().decode())
        price = float(doc["data"]["amount"])
        return price if math.isfinite(price) and price > 0 else None
    except (URLError, HTTPError, KeyError, ValueError, TypeError):
        return None


def ema(values: list[float], span: int) -> float:
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1.0 - k)
    return out


def realised_vol(closes: list[float]) -> float:
    if len(closes) < 8:
        return 0.0
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
    if len(rets) < 4:
        return 0.0
    mean = sum(rets) / len(rets)
    return math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))


def target_weight(closes: list[float]) -> float:
    """0..PER_ASSET_CAP long weight; 0 unless trend and momentum agree."""
    if len(closes) < 20:
        return 0.0
    fast, slow = ema(closes, 6), ema(closes, 18)
    trend = (fast - slow) / slow if slow > 0 else 0.0
    momentum = closes[-1] / closes[-7] - 1.0 if closes[-7] > 0 else 0.0
    if trend <= 0.0015 or momentum <= 0.0:
        return 0.0
    strength = min(1.0, trend / 0.01)              # full size only on a clear trend
    vol = realised_vol(closes[-24:])
    vol_scale = 1.0 if vol <= 0.004 else max(0.35, 0.004 / vol)
    return PER_ASSET_CAP * strength * vol_scale


class Bot:
    def __init__(self, base: str, key: str, commit8: str) -> None:
        self.base, self.key, self.commit8 = base, key, commit8
        self.history: dict[str, deque[float]] = {s: deque(maxlen=96) for s in SYMBOLS}
        self.seq = 0
        self.peak_equity = 0.0
        if STATE_PATH.is_file():
            try:
                saved = json.loads(STATE_PATH.read_text())
                self.seq = int(saved.get("seq", 0))
                self.peak_equity = float(saved.get("peak_equity", 0.0))
            except (ValueError, TypeError):
                pass

    def save_state(self) -> None:
        STATE_PATH.write_text(json.dumps({"seq": self.seq, "peak_equity": self.peak_equity}))

    def place(self, symbol: str, side: str, notional: float | None = None, qty: float | None = None) -> None:
        if os.environ.get("DRY_RUN") == "1":
            log(f"DRY_RUN would {side} {symbol} notional={notional} qty={qty}")
            return
        self.seq += 1
        order: dict = {
            "client_order_id": f"mf1.{self.commit8}.{self.seq}",
            "symbol": symbol,
            "asset_class": "crypto",
            "side": side,
            "type": "market",
            "time_in_force": "gtc",
        }
        if notional is not None:
            order["notional"] = f"{notional:.2f}"
        if qty is not None:
            order["qty"] = f"{qty:.8f}"
        accepted = api(self.base, self.key, "/v1/orders", order)
        status = (accepted.get("order") or {}).get("status", "accepted")
        log(f"{side} {symbol} {order.get('notional') or order.get('qty')} "
            f"id={order['client_order_id']} status={status}")
        self.save_state()

    def step(self) -> None:
        account = api(self.base, self.key, "/v1/account")
        equity = float(account.get("equity") or 0.0)
        if not math.isfinite(equity) or equity <= 0:
            raise RuntimeError("equity unavailable")
        self.peak_equity = max(self.peak_equity, equity)
        drawdown = 1.0 - equity / self.peak_equity if self.peak_equity > 0 else 0.0

        positions: dict[str, float] = {}
        for item in api(self.base, self.key, "/v1/positions").get("items", []):
            positions[str(item["symbol"])] = float(item.get("qty") or 0.0)

        prices: dict[str, float] = {}
        for symbol in SYMBOLS:
            price = spot_price(symbol)
            if price is not None:
                prices[symbol] = price
                self.history[symbol].append(price)

        weights = {s: target_weight(list(self.history[s])) if s in prices else 0.0 for s in SYMBOLS}
        gross = sum(weights.values())
        if gross > GROSS_CAP:
            weights = {s: w * GROSS_CAP / gross for s, w in weights.items()}
        if drawdown > MAX_DRAWDOWN_FLATTEN:
            log(f"drawdown {drawdown:.2%} past flatten line; targets -> 0")
            weights = {s: 0.0 for s in SYMBOLS}

        for symbol in SYMBOLS:
            if symbol not in prices:
                log(f"no spot price for {symbol}; skipping")
                continue
            price = prices[symbol]
            held_qty = positions.get(symbol, 0.0)
            delta = equity * weights[symbol] - held_qty * price
            if abs(delta) < equity * REBALANCE_BAND:
                continue
            if delta > 0:
                self.place(symbol, "buy", notional=delta)
            else:
                sell_qty = min(held_qty, abs(delta) / price)
                if sell_qty > 0:
                    self.place(symbol, "sell", qty=sell_qty)
        self.save_state()


def main() -> int:
    key = os.environ.get("CT_API_KEY", "").strip()
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if not key:
        print("CT_API_KEY is required", file=sys.stderr)
        return 1
    if not COMMIT8_RE.match(commit8):
        print("RACE_COMMIT8 must be the first 8 hex chars of the submitted commit", file=sys.stderr)
        return 1
    base = (os.environ.get("PREDICTED_API_URL", "").strip()
            or os.environ.get("CT_API_URL", "").strip()
            or "https://api.predicted.gg")
    poll = max(30, int(os.environ.get("POLL_INTERVAL_SEC", "180")))
    bot = Bot(base, key, commit8)
    log(f"Asep Paper Alpha starting: symbols={','.join(SYMBOLS)} cap={PER_ASSET_CAP:.0%}/asset "
        f"gross<={GROSS_CAP:.0%} commit8={commit8}")
    while True:
        try:
            bot.step()
        except Exception as exc:  # keep racing through transient API errors
            log(f"cycle error: {exc}")
        if os.environ.get("ONCE") == "1":
            return 0
        time.sleep(poll)


if __name__ == "__main__":
    raise SystemExit(main())
