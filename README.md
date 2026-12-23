# Asep Paper Alpha Steady Crypto Momentum

[![make.fun](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/Alim-14-code/predicted-crypto-race-01-r1/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/Alim-14-code/predicted-crypto-race-01-r1/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01)

## Strategy

This bot implements a crypto momentum strategy for predicted.gg paper trading with a focus on steady, low-variance MPPM (Momentum Per Position per Month) performance.

**Universe:** BTC-USD, ETH-USD, SOL-USD

**Signal:** Blended momentum across 1-day (50%), 7-day (30%), and 30-day (20%) lookbacks. Only symbols with positive blended momentum are held.

**Sizing:** Inverse-volatility weighting (30-day realized vol), scaled to respect:
- Gross exposure cap: 30% of equity
- Single position cap: 10% of equity

**Execution:** Market orders, `asset_class=crypto`, `time_in_force=gtc`, tagged with `client_order_id=mf1.<commit8>.<n>`.

**Rebalancing:** Triggered when any position drifts >1% of equity from target, with a minimum trade size of $500.

## Bind

The bot reads credentials from environment variables:

```bash
export CT_API_KEY="your_api_key"
export CT_API_SECRET="your_api_secret"
```

API base URL: `https://api.predicted.gg`

## Dry-run

By default the bot runs in **dry-run mode** — it prints planned trades but does not submit them.

```bash
# Dry-run (default)
python3 bot.py

# Live trading
python3 bot.py --live

# Close all positions
python3 bot.py --close
```

The `--close` flag liquidates all crypto positions immediately (works in both dry-run and live modes).