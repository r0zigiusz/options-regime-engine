"""Jobs: nightly batch (history + full report) and intraday scan (regime changes)."""
import asyncio
import logging

from . import db, telegram
from .chain import term_and_skew
from .ib_client import IBClient
from .metrics import hv, iv_percentile, iv_rank, ma_slope, sma, trend
from .regime import describe, market_label, vol_bias, vol_level, vrp

log = logging.getLogger(__name__)
_lock = asyncio.Lock()  # jobs never run concurrently (market-data line limits)

FULL_HISTORY_MIN = 260   # below this many rows, fetch the full history


async def _qualify_all(ibc: IBClient, unds: list[dict]) -> dict:
    out = {}
    for u in unds:
        c = await ibc.contract(u)
        if c is not None:
            out[u["ticker"]] = c
    return out


async def _ticker_regime(conn, ibc: IBClient, u: dict, contract, live: dict,
                         source: str, market: str) -> dict:
    t = u["ticker"]
    closes = await db.load_closes(conn, t)
    ivs = await db.load_iv(conn, t)

    spot = live.get("spot") or (float(closes.iloc[-1]) if len(closes) else None)
    iv30 = live.get("iv30") or (float(ivs.iloc[-1]) if len(ivs) else None)

    row: dict = {"ticker": t, "source": source, "spot": spot, "iv30": iv30}
    row["ivr"] = iv_rank(ivs, iv30)
    row["ivp"] = iv_percentile(ivs, iv30)
    row["hv20"], row["hv60"] = hv(closes, 20), hv(closes, 60)
    row["iv_hv"] = iv30 / row["hv20"] if iv30 and row["hv20"] else None
    row["ma50"], row["ma200"] = sma(closes, 50), sma(closes, 200)
    row["trend"] = trend(spot, row["ma50"], row["ma200"], ma_slope(closes))

    if spot:
        try:
            row.update(await term_and_skew(ibc.ib, contract, spot))
        except Exception as e:  # noqa: BLE001
            log.warning("%s: term/skew failed: %s", t, e)

    row["vol_level"] = vol_level(row["ivr"])
    row["vrp"] = vrp(row["iv_hv"])
    row["vol_bias"] = vol_bias(row["vol_level"], row["vrp"])
    row["structures"], row["notes"] = describe(
        row["trend"], row["vol_bias"], row.get("term_ratio"), row.get("skew_25d"), market)
    return row


def _market(vix: float | None, vix3m: float | None, spy_trend: str, source: str) -> dict:
    ratio = vix / vix3m if vix and vix3m else None
    return {"source": source, "vix": vix, "vix3m": vix3m, "vix_ratio": ratio,
            "spy_trend": spy_trend, "label": market_label(ratio)}


async def _spy_trend(conn) -> str:
    closes = await db.load_closes(conn, "SPY")
    if not len(closes):
        return "UNKNOWN"
    return trend(float(closes.iloc[-1]), sma(closes, 50), sma(closes, 200), ma_slope(closes))


async def nightly(ibc: IBClient) -> None:
    async with _lock:
        log.info("Nightly: start")
        await ibc.ensure()
        async with db.connect() as conn:
            unds = await db.get_underlyings(conn)
            contracts = await _qualify_all(ibc, unds)

            # 1. History (incremental after the first full backfill)
            for u in unds:
                t, c = u["ticker"], contracts.get(u["ticker"])
                if c is None:
                    continue
                full = await db.count_rows(conn, "daily_bars", t) < FULL_HISTORY_MIN
                await db.upsert_bars(conn, t, await ibc.daily_bars(c, "2 Y" if full else "15 D"))
                if u["has_options"]:
                    full_iv = await db.count_rows(conn, "iv_daily", t) < FULL_HISTORY_MIN
                    await db.upsert_iv(conn, t, await ibc.iv_history(c, "1 Y" if full_iv else "15 D"))
                log.info("Nightly: %s history OK", t)

            # 2. Market regime from daily closes
            vix = await db.load_closes(conn, "VIX", 5)
            vix3m = await db.load_closes(conn, "VIX3M", 5)
            market = _market(float(vix.iloc[-1]) if len(vix) else None,
                             float(vix3m.iloc[-1]) if len(vix3m) else None,
                             await _spy_trend(conn), "nightly")
            await db.insert_market(conn, market)

            # 3. Regime per ticker
            opt_unds = [u for u in unds if u["has_options"] and u["ticker"] in contracts]
            live = await ibc.live_quotes({u["ticker"]: contracts[u["ticker"]] for u in opt_unds})
            rows = []
            for u in opt_unds:
                row = await _ticker_regime(conn, ibc, u, contracts[u["ticker"]],
                                           live.get(u["ticker"], {}), "nightly", market["label"])
                await db.insert_regime(conn, row)
                rows.append(row)

        await telegram.send(telegram.full_report(market, rows, "End-of-day report"))
        log.info("Nightly: done (%s tickers)", len(rows))


async def intraday(ibc: IBClient) -> None:
    async with _lock:
        log.info("Intraday: start")
        await ibc.ensure()
        async with db.connect() as conn:
            unds = await db.get_underlyings(conn)
            contracts = await _qualify_all(ibc, unds)
            live = await ibc.live_quotes(contracts)

            prev_m = await db.last_market(conn)
            market = _market(live.get("VIX", {}).get("spot"), live.get("VIX3M", {}).get("spot"),
                             await _spy_trend(conn), "intraday")
            await db.insert_market(conn, market)

            changes: list[str] = []
            if prev_m and prev_m["label"] != market["label"] and market["label"] != "UNKNOWN":
                changes.append(f"Market: {prev_m['label']} -> {market['label']}")

            for u in unds:
                t = u["ticker"]
                if not u["has_options"] or t not in contracts:
                    continue
                prev = await db.last_regime(conn, t)
                row = await _ticker_regime(conn, ibc, u, contracts[t], live.get(t, {}),
                                           "intraday", market["label"])
                await db.insert_regime(conn, row)
                if prev and (prev["vol_bias"], prev["trend"]) != (row["vol_bias"], row["trend"]):
                    structs = ", ".join(row["structures"]) or "none"
                    changes.append(f"{t}: {prev['trend']}/{prev['vol_bias']} -> "
                                   f"{row['trend']}/{row['vol_bias']} (IVR {row['ivr'] or 0:.0f}). "
                                   f"Regime-consistent structures: {structs}")

        if changes:
            await telegram.send(telegram.change_report(market, changes))
        log.info("Intraday: done, changes: %s", len(changes))
