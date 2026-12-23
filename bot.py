#!/usr/bin/env python3
"""
Crypto momentum bot for predicted.gg paper trading.

Symbols: BTC-USD, ETH-USD, SOL-USD
Blended momentum signal, hold only positive momentum.
Inverse-volatility weights, gross cap 30% equity, single cap 10%.
Market orders, asset_class=crypto, time_in_force=gtc.
Tagged client_order_id: mf1.<commit8>.<n>
Rebalance on drift > 1%, min trade $500.
Dry-run by default, --live to trade, --close sells all.
API key from CT_API_KEY, base https://api.predicted.gg

Designed for steady low-variance MPPM focus.
"""
import os
import sys
import json
import time
import hmac
import hashlib
import base64
import argparse
import subprocess
from urllib import request, parse, error
from typing import Dict, List, Optional, Tuple


SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD"]
BASE_URL = "https://api.predicted.gg"
GROSS_CAP = 0.30
SINGLE_CAP = 0.10
DRIFT_THRESHOLD = 0.01
MIN_TRADE_USD = 500.0
LOOKBACK_DAYS = 30
MOMENTUM_WEIGHTS = [0.5, 0.3, 0.2]  # 1d, 7d, 30d


def get_commit_hash() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=8", "HEAD"],
            capture_output=True, text=True, cwd=os.path.dirname(__file__)
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return "unknown"


def make_client_order_id(commit8: str, n: int) -> str:
    return f"mf1:{commit8}.{n}"


def sign_request(api_key: str, secret: str, method: str, path: str, body: str = "") -> Dict[str, str]:
    timestamp = str(int(time.time() * 1000))
    message = f"{timestamp}{method}{path}{body}"
    signature = base64.b64encode(
        hmac.new(secret.encode(), message.encode(), hashlib.sha256).digest()
    ).decode()
    return {
        "X-API-Key": api_key,
        "X-Timestamp": timestamp,
        "X-Signature": signature,
        "Content-Type": "application/json",
    }


def http_request(method: str, path: str, headers: Dict[str, str], body: Optional[dict] = None) -> Tuple[int, dict]:
    url = BASE_URL + path
    data = json.dumps(body).encode() if body else None
    req = request.Request(url, data=data, headers=headers, method=method)
    try:
        with request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode())
    except error.HTTPError as e:
        return e.code, json.loads(e.read().decode()) if e.read() else {}
    except Exception as e:
        return 0, {"error": str(e)}


def fetch_equity(api_key: str, secret: str) -> float:
    headers = sign_request(api_key, secret, "GET", "/v1/account")
    status, data = http_request("GET", "/v1/account", headers)
    if status == 200:
        return float(data.get("equity", 0))
    return 0.0


def fetch_positions(api_key: str, secret: str) -> Dict[str, float]:
    headers = sign_request(api_key, secret, "GET", "/v1/positions")
    status, data = http_request("GET", "/v1/positions", headers)
    positions = {}
    if status == 200:
        for pos in data.get("positions", []):
            if pos.get("asset_class") == "crypto":
                positions[pos["symbol"]] = float(pos.get("qty", 0))
    return positions


def fetch_prices(api_key: str, secret: str) -> Dict[str, float]:
    headers = sign_request(api_key, secret, "GET", "/v1/market/quotes")
    params = parse.urlencode({"symbols": ",".join(SYMBOLS)})
    status, data = http_request("GET", f"/v1/market/quotes?{params}", headers)
    prices = {}
    if status == 200:
        for quote in data.get("quotes", []):
            prices[quote["symbol"]] = float(quote.get("last", 0))
    return prices


def fetch_history(api_key: str, secret: str, symbol: str, days: int) -> List[float]:
    headers = sign_request(api_key, secret, "GET", "/v1/market/history")
    params = parse.urlencode({"symbol": symbol, "days": days, "interval": "1d"})
    status, data = http_request("GET", f"/v1/market/history?{params}", headers)
    closes = []
    if status == 200:
        for bar in data.get("bars", []):
            closes.append(float(bar.get("close", 0)))
    return closes


def compute_momentum(closes: List[float]) -> float:
    if len(closes) < 2:
        return 0.0
    returns = []
    for i in range(1, min(len(closes), 31)):
        ret = (closes[-i] - closes[-i-1]) / closes[-i-1] if closes[-i-1] != 0 else 0
        returns.append(ret)
    if not returns:
        return 0.0
    # Blended: 1d (50%), 7d (30%), 30d (20%)
    mom_1d = returns[0] if len(returns) >= 1 else 0
    mom_7d = sum(returns[:7]) / min(7, len(returns)) if len(returns) >= 7 else 0
    mom_30d = sum(returns[:30]) / min(30, len(returns)) if len(returns) >= 30 else 0
    return MOMENTUM_WEIGHTS[0] * mom_1d + MOMENTUM_WEIGHTS[1] * mom_7d + MOMENTUM_WEIGHTS[2] * mom_30d


def compute_volatility(closes: List[float]) -> float:
    if len(closes) < 2:
        return 1.0
    returns = []
    for i in range(1, min(len(closes), 31)):
        ret = (closes[-i] - closes[-i-1]) / closes[-i-1] if closes[-i-1] != 0 else 0
        returns.append(ret)
    if not returns:
        return 1.0
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / len(returns)
    return max(var ** 0.5, 1e-6)


def place_order(api_key: str, secret: str, symbol: str, side: str, qty: float, client_order_id: str) -> bool:
    body = {
        "symbol": symbol,
        "side": side,
        "type": "market",
        "qty": str(qty),
        "asset_class": "crypto",
        "time_in_force": "gtc",
        "client_order_id": client_order_id,
    }
    headers = sign_request(api_key, secret, "POST", "/v1/orders", json.dumps(body))
    status, data = http_request("POST", "/v1/orders", headers, body)
    return status in (200, 201)


def close_all(api_key: str, secret: str, positions: Dict[str, float], commit8: str) -> None:
    n = 0
    for symbol, qty in positions.items():
        if qty > 0:
            n += 1
            cid = make_client_order_id(commit8, n)
            place_order(api_key, secret, symbol, "sell", qty, cid)
            print(f"Close {symbol}: sell {qty} (cid={cid})")


def rebalance(api_key: str, secret: str, live: bool, commit8: str) -> None:
    equity = fetch_equity(api_key, secret)
    if equity <= 0:
        print("Failed to fetch equity")
        return

    positions = fetch_positions(api_key, secret)
    prices = fetch_prices(api_key, secret)

    # Compute signals
    signals = {}
    vols = {}
    for sym in SYMBOLS:
        closes = fetch_history(api_key, secret, sym, LOOKBACK_DAYS)
        signals[sym] = compute_momentum(closes)
        vols[sym] = compute_volatility(closes)

    # Filter positive momentum only
    positive = {s: sig for s, sig in signals.items() if sig > 0}
    if not positive:
        print("No positive momentum symbols")
        if live:
            close_all(api_key, secret, positions, commit8)
        return

    # Inverse-vol weights
    inv_vols = {s: 1.0 / vols[s] for s in positive}
    total_inv = sum(inv_vols.values())
    raw_weights = {s: inv_vols[s] / total_inv for s in positive}

    # Apply caps
    for s in raw_weights:
        raw_weights[s] = min(raw_weights[s], SINGLE_CAP)
    total_weight = sum(raw_weights.values())
    if total_weight > GROSS_CAP:
        scale = GROSS_CAP / total_weight
        for s in raw_weights:
            raw_weights[s] *= scale

    # Target quantities
    target_qty = {}
    for s, w in raw_weights.items():
        px = prices.get(s, 0)
        if px > 0:
            target_qty[s] = (equity * w) / px
        else:
            target_qty[s] = 0

    # Current quantities
    current_qty = {s: positions.get(s, 0) for s in SYMBOLS}

    # Compute drift and trades
    trades = []
    n = 0
    for s in SYMBOLS:
        curr = current_qty.get(s, 0)
        tgt = target_qty.get(s, 0)
        px = prices.get(s, 0)
        if px <= 0:
            continue
        curr_val = curr * px
        tgt_val = tgt * px
        if equity > 0:
            drift = abs(curr_val - tgt_val) / equity
        else:
            drift = 0
        if drift > DRIFT_THRESHOLD:
            diff = tgt - curr
            trade_val = abs(diff) * px
            if trade_val >= MIN_TRADE_USD:
                side = "buy" if diff > 0 else "sell"
                trades.append((s, side, abs(diff), trade_val))

    if not trades:
        print("No trades needed (drift within threshold or below min trade)")
        return

    print(f"Equity: ${equity:,.2f}")
    for s, side, qty, val in trades:
        n += 1
        cid = make_client_order_id(commit8, n)
        print(f"Trade: {side.upper()} {qty:.6f} {s} (~${val:,.2f}) cid={cid}")
        if live:
            ok = place_order(api_key, secret, s, side, qty, cid)
            print(f"  -> {'OK' if ok else 'FAILED'}")
        else:
            print(f"  -> DRY RUN")


def main() -> int:
    parser = argparse.ArgumentParser(description="Crypto momentum bot for predicted.gg")
    parser.add_argument("--live", action="store_true", help="Execute trades (default: dry-run)")
    parser.add_argument("--close", action="store_true", help="Sell all positions and exit")
    args = parser.parse_args()

    api_key = os.environ.get("CT_API_KEY")
    api_secret = os.environ.get("CT_API_SECRET")
    if not api_key or not api_secret:
        print("CT_API_KEY and CT_API_SECRET must be set", file=sys.stderr)
        return 1

    commit8 = get_commit_hash()

    if args.close:
        positions = fetch_positions(api_key, api_secret)
        close_all(api_key, api_secret, positions, commit8)
        return 0

    rebalance(api_key, api_secret, args.live, commit8)
    return 0


if __name__ == "__main__":
    sys.exit(main())