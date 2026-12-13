"""Term structure (front vs back ATM IV) and 25-delta skew from the option chain.

Market-data line budget: front ~2 x 9 contracts + 2 back contracts, snapshots in
batches of 40, which stays within the default limit of 100 concurrent lines.
"""
import logging
from datetime import date, datetime

from ib_async import IB, Contract, Option

from .ib_client import _num
from .metrics import iv_at_abs_delta

log = logging.getLogger(__name__)

FRONT_TARGET, FRONT_RANGE = 30, (18, 50)
BACK_TARGET, BACK_RANGE = 90, (65, 130)
STRIKES_PER_SIDE = 8
BATCH = 40


def _dte(exp: str, today: date) -> int:
    return (datetime.strptime(exp, "%Y%m%d").date() - today).days


def _pick_exp(exps: list[str], today: date, target: int, rng: tuple[int, int]) -> str | None:
    cands = [e for e in exps if rng[0] <= _dte(e, today) <= rng[1]]
    return min(cands, key=lambda e: abs(_dte(e, today) - target)) if cands else None


async def _snap(ib: IB, contracts: list[Contract]) -> list:
    out = []
    for i in range(0, len(contracts), BATCH):
        out += await ib.reqTickersAsync(*contracts[i:i + BATCH])
    return out


async def term_and_skew(ib: IB, und: Contract, spot: float) -> dict:
    today = date.today()
    res: dict = {}
    chains = await ib.reqSecDefOptParamsAsync(und.symbol, "", und.secType, und.conId)
    chain = next((c for c in chains if c.exchange == "SMART" and c.tradingClass == und.symbol), None) \
        or next((c for c in chains if c.exchange == "SMART"), None)
    if chain is None:
        log.warning("%s: no SMART option chain", und.symbol)
        return res

    exps = sorted(chain.expirations)
    front = _pick_exp(exps, today, FRONT_TARGET, FRONT_RANGE)
    back = _pick_exp(exps, today, BACK_TARGET, BACK_RANGE)
    strikes = sorted(k for k in chain.strikes if 0.80 * spot <= k <= 1.20 * spot)
    if not front or not strikes:
        return res

    atm = min(strikes, key=lambda k: abs(k - spot))
    puts_k = [k for k in strikes if k <= atm][-STRIKES_PER_SIDE:]
    calls_k = [k for k in strikes if k >= atm][:STRIKES_PER_SIDE]

    def opt(exp: str, k: float, right: str) -> Option:
        return Option(und.symbol, exp, k, right, "SMART", tradingClass=chain.tradingClass,
                      multiplier=chain.multiplier, currency="USD")

    wanted = [opt(front, k, "P") for k in puts_k] + [opt(front, k, "C") for k in calls_k]
    if back:
        wanted += [opt(back, atm, "P"), opt(back, atm, "C")]

    # Not every strike exists for every expiry: qualification filters them out
    qualified = [c for c in await ib.qualifyContractsAsync(*wanted) if isinstance(c, Contract) and c.conId]
    tickers = await _snap(ib, qualified)

    put_pts, call_pts, atm_front, atm_back = [], [], [], []
    for t in tickers:
        g = t.modelGreeks
        if g is None:
            continue
        iv, delta = _num(g.impliedVol), g.delta
        if iv is None or delta is None:
            continue
        c = t.contract
        if c.lastTradeDateOrContractMonth == front:
            (put_pts if c.right == "P" else call_pts).append((abs(delta), iv))
            if c.strike == atm:
                atm_front.append(iv)
        elif c.lastTradeDateOrContractMonth == back and c.strike == atm:
            atm_back.append(iv)

    res["front_dte"] = _dte(front, today)
    res["back_dte"] = _dte(back, today) if back else None
    res["atm_iv_front"] = sum(atm_front) / len(atm_front) if atm_front else None
    res["atm_iv_back"] = sum(atm_back) / len(atm_back) if atm_back else None
    if res["atm_iv_front"] and res["atm_iv_back"]:
        res["term_ratio"] = res["atm_iv_front"] / res["atm_iv_back"]
    res["put25_iv"] = iv_at_abs_delta(put_pts, 0.25)
    res["call25_iv"] = iv_at_abs_delta(call_pts, 0.25)
    if res["put25_iv"] and res["call25_iv"]:
        res["skew_25d"] = (res["put25_iv"] - res["call25_iv"]) * 100  # vol points
    if not tickers or res["atm_iv_front"] is None:
        log.warning("%s: no greeks in snapshots (check OPRA subscription / market data type)",
                    und.symbol)
    return res
