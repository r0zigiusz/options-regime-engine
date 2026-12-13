"""IB Gateway connection: reconnect, contract cache, historical and live data."""
import asyncio
import logging
import math
from datetime import date

from ib_async import IB, Contract, Index, Stock
from ib_async.ib import StartupFetch

from .config import settings

log = logging.getLogger(__name__)

# IBKR historical-data pacing: ~60 requests / 10 min. Keep a safe gap.
HIST_PAUSE_S = 1.5


def _num(x) -> float | None:
    """IBKR returns nan or -1 when a value is missing."""
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or v <= 0:
        return None
    return v


class IBClient:
    def __init__(self) -> None:
        self.ib = IB()
        self._contracts: dict[str, Contract] = {}

    async def ensure(self) -> IB:
        if self.ib.isConnected():
            return self.ib
        delay = 2
        for attempt in range(1, 9):
            try:
                await self.ib.connectAsync(
                    settings.ib_host,
                    settings.ib_port,
                    clientId=settings.ib_client_id,
                    timeout=20,
                    readonly=True,
                    fetchFields=StartupFetch(0),  # do not fetch positions/orders on startup
                )
                self.ib.reqMarketDataType(settings.market_data_type)
                log.info("Connected to IB Gateway %s:%s", settings.ib_host, settings.ib_port)
                return self.ib
            except Exception as e:  # noqa: BLE001
                log.warning("Connection attempt %s failed: %s (retry in %ss)", attempt, e, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)
        raise ConnectionError("Could not connect to IB Gateway")

    def disconnect(self) -> None:
        if self.ib.isConnected():
            self.ib.disconnect()

    async def contract(self, u: dict) -> Contract | None:
        t = u["ticker"]
        if t in self._contracts:
            return self._contracts[t]
        ib = await self.ensure()
        if u["sec_type"] == "IND":
            c = Index(t, u["exchange"], u["currency"])
        else:
            c = Stock(t, "SMART", u["currency"])
        q = await ib.qualifyContractsAsync(c)
        if not q or q[0] is None:
            log.error("Could not qualify contract %s", t)
            return None
        self._contracts[t] = q[0]
        return q[0]

    async def daily_bars(self, c: Contract, duration: str) -> list[dict]:
        ib = await self.ensure()
        bars = await ib.reqHistoricalDataAsync(
            c, endDateTime="", durationStr=duration, barSizeSetting="1 day",
            whatToShow="TRADES", useRTH=True, formatDate=1,
        )
        await asyncio.sleep(HIST_PAUSE_S)
        out = []
        for b in bars or []:
            d = b.date if isinstance(b.date, date) else date.fromisoformat(str(b.date)[:10])
            out.append({"date": d, "open": b.open, "high": b.high, "low": b.low,
                        "close": b.close, "volume": b.volume})
        return out

    async def iv_history(self, c: Contract, duration: str) -> list[tuple[date, float]]:
        """Underlying IV30 as computed by IBKR, daily closes."""
        ib = await self.ensure()
        bars = await ib.reqHistoricalDataAsync(
            c, endDateTime="", durationStr=duration, barSizeSetting="1 day",
            whatToShow="OPTION_IMPLIED_VOLATILITY", useRTH=True, formatDate=1,
        )
        await asyncio.sleep(HIST_PAUSE_S)
        out = []
        for b in bars or []:
            d = b.date if isinstance(b.date, date) else date.fromisoformat(str(b.date)[:10])
            v = _num(b.close)
            if v is not None:
                out.append((d, v))
        return out

    async def live_quotes(self, contracts: dict[str, Contract], wait_s: float = 4.0) -> dict:
        """Short stream: price + underlying IV30 (generic tick 106).
        Returns {ticker: {"spot": float|None, "iv30": float|None}}."""
        ib = await self.ensure()
        tickers = {}
        for sym, c in contracts.items():
            gen = "106" if c.secType == "STK" else ""
            tickers[sym] = ib.reqMktData(c, gen, False, False)
        await asyncio.sleep(wait_s)
        out = {}
        for sym, t in tickers.items():
            spot = _num(t.marketPrice()) or _num(t.last) or _num(t.close)
            out[sym] = {"spot": spot, "iv30": _num(getattr(t, "impliedVolatility", None))}
            ib.cancelMktData(t.contract)
        return out
