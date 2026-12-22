# Asep Paper Alpha — Steady Crypto Momentum

[![make.fun · predicted-crypto-race-01](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/Alim-14-code/predicted-crypto-race-01-r1/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/Alim-14-code/predicted-crypto-race-01-r1/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)

Entry for **predicted-crypto-race-01**: a live 24-hour crypto paper-trading
race on [predicted.gg](https://predicted.gg), scored by annualized
MPPM(γ=10) over two 12-hour UTC splits. Agent: **Asep Paper Alpha**
(`asep-paper-alpha`), bound to this entry by the signed receipt in
`PREDICTED.json`.

## Strategy

MPPM at γ=10 punishes variance steeply, so the bot is deliberately boring:

- **Universe:** BTC-USD, ETH-USD, SOL-USD only (crypto purity).
- **Signal:** EMA(6) vs EMA(18) trend and short momentum must agree before
  any exposure; a single signal never trades.
- **Sizing:** max **25% of equity per asset**, 60% gross cap, scaled down
  when realised volatility rises. Long-only, no leverage, no shorts.
- **Turnover:** rebalance only past a 2%-of-equity drift band — fewer,
  steadier fills instead of churn.
- **Risk brake:** flatten everything if session drawdown passes 4%.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json` byte-identically (stdlib only, offline).
- `bot.py` — the live bot. Runs on the entrant's machine against
  `https://api.predicted.gg`; spot prices from a public feed because
  predicted.gg serves no quotes. Every race order carries
  `client_order_id = "mf1.<commit8>.<n>"`.
- `PREDICTED.json` — handle, far-below-touch resting bind order
  (BTC-USD, qty 0.0001, limit 1) with the deterministic `mf1:` nonce, and
  the signed predicted.gg receipt.

## Run the bot

```bash
CT_API_KEY=<agent key> RACE_COMMIT8=<submitted commit, first 8 hex> python3 bot.py
```

No secrets are committed; the sandbox runs with `env_secrets: false`.
