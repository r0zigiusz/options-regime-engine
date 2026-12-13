# Options Regime Engine

A small research engine that classifies the **volatility and trend regime** of US
equities/ETFs with listed options, using data from Interactive Brokers. It collects
daily price and implied-volatility history, computes standard volatility metrics, and
labels each underlying on a trend × volatility grid. Results are stored in PostgreSQL
and summarised in a periodic report (Telegram or log).

> **Research and educational project — not investment advice.** The engine only
> *describes* market conditions. The "regime-consistent structures" attached to each
> regime are the textbook mapping between a volatility regime and option structure
> types, included as an annotation for study; they are not recommendations to buy or
> sell anything. The IB Gateway runs with a read-only API; the code never places orders.

---

## What it measures

Per underlying:

| Metric | Definition |
|---|---|
| **IV30** | 30-day implied volatility of the underlying as reported by IBKR |
| **IVR** | IV rank: position of current IV30 within its 252-session min–max range |
| **IVP** | IV percentile: share of the last 252 sessions with IV30 below today's |
| **HV20 / HV60** | Annualised close-to-close realised volatility (log returns) |
| **IV/HV** | Implied vs. realised volatility — a proxy for the volatility risk premium |
| **Term ratio** | ATM IV of the front expiry (~30 DTE) / back expiry (~90 DTE); > 1 = backwardation |
| **25Δ skew** | IV of the 25-delta put minus IV of the 25-delta call, in vol points (linear interpolation over the chain, no extrapolation) |
| **MA50 / MA200, trend** | BULL if spot > MA50 > MA200 with a rising MA50; BEAR in the mirror case; otherwise NEUTRAL |

Market-wide: **VIX / VIX3M** ratio (CALM < 0.90 ≤ ELEVATED ≤ 1.00 < STRESS) and the SPY
trend.

## Classification

```
vol_level : IVR  < 25 → LOW,  25–50 → MID,  ≥ 50 → HIGH
vrp       : IV/HV < 1.00 → CHEAP,  1.00–1.15 → FAIR,  ≥ 1.15 → RICH
vol_bias  : LONG_VOL  if vol is LOW or CHEAP
            SHORT_VOL if HIGH and FAIR/RICH, or MID and RICH
            NEUTRAL   otherwise
regime    : (trend ∈ {BULL, NEUTRAL, BEAR}) × (vol_bias ∈ {LONG_VOL, NEUTRAL, SHORT_VOL})
```

Each of the nine regimes maps to a list of option structure types that are typically
discussed for that regime (`backend/app/regime.py`, `REGIME_STRUCTURES`). Descriptive
notes are added for backwardation, steep put skew, and stress in the VIX term structure.
All thresholds live in one place at the top of `regime.py`.

## Architecture

```
IB Gateway (Docker, IBC auto-login, read-only API)
      │  ib_async: historical bars, IV history, live snapshots, option chain greeks
      ▼
backend (Python, asyncio + APScheduler)
  ├─ nightly   Mon–Fri 16:40 ET   backfill/increment history, full regime report
  └─ intraday  Mon–Fri every 30 min 10:00–15:30 ET   report only on regime changes
      │
      ├─► PostgreSQL  underlyings, daily_bars, iv_daily, regime_snapshots, market_regime
      └─► Telegram (optional) / log
```

```
backend/app/
  ib_client.py   connection with backoff, contract cache, historical + live data, pacing
  chain.py       front/back expiry selection, ATM IV, 25Δ skew from the option chain
  metrics.py     pure math: HV, IVR, IVP, moving averages, trend, IV interpolation
  regime.py      pure classification logic and thresholds
  jobs.py        nightly and intraday jobs (serialised by a lock: market-data line limits)
  db.py          psycopg async access layer
  telegram.py    report formatting and delivery
  main.py        CLI and scheduler
sql/001_init.sql schema + example universe (SPY, QQQ, IWM, VIX, VIX3M)
```

Design notes:
- Schedules run in exchange time (America/New_York), which avoids US/EU DST mismatches.
- Option-chain snapshots are batched to stay inside the default limit of 100 concurrent
  market-data lines; historical requests are paced for IBKR limits.
- `metrics.py` and `regime.py` have no I/O and are covered by unit tests.

## Setup

Requirements: Docker, a PostgreSQL database, an IBKR account with market-data
subscriptions for US equities/options (OPRA) and CBOE indices (VIX, VIX3M). Using a
dedicated IBKR username for the API avoids session conflicts with your own TWS login.

```bash
cp .env.example .env              # fill in IBKR credentials, DATABASE_URL, optional Telegram
psql "$DATABASE_URL" -f sql/001_init.sql
mkdir -p data/tws_settings && chown -R 1000:1000 data
docker compose up -d ib-gateway
docker compose logs -f ib-gateway # confirm 2FA if prompted, wait for "Login has completed"
```

Connectivity check and initial backfill (use a different client id than the scheduler):

```bash
docker compose build backend
docker compose run --rm -e IB_CLIENT_ID=21 backend python -m app.main --once check
docker compose run --rm -e IB_CLIENT_ID=21 backend python -m app.main --once nightly
```

Long-running mode:

```bash
docker compose up -d backend
```

To add an underlying, insert a row into `underlyings`.

Optional: set `VNC_SERVER_PASSWORD` and open an SSH tunnel
(`ssh -L 5900:localhost:5900 <host>`) to view the gateway window.

## Tests

```bash
cd backend && pip install -r requirements.txt && python -m pytest -q
```

## Limitations

- US market holidays are not filtered: jobs run, data simply does not change.
- Skew and term structure need live OPRA data; with delayed data
  (`IB_MARKET_DATA_TYPE=3`) option greeks may be missing.
- IVR/IVP need at least 60 sessions of IV history and are only meaningful after ~252;
  the first nightly run backfills one year.
- IV30 is IBKR's own estimate; other vendors compute it differently.
- Thresholds are conventional round numbers, not fitted or validated; the regime labels
  have not been tested for predictive value.

## License

No license is granted at this time; the code is published for reading and educational
reference.
