"""Postgres access layer (psycopg async)."""
from contextlib import asynccontextmanager
from datetime import date

import pandas as pd
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import settings


@asynccontextmanager
async def connect():
    # prepare_threshold=None: safe behind transaction/session poolers (e.g. PgBouncer)
    conn = await psycopg.AsyncConnection.connect(
        settings.database_url, row_factory=dict_row, prepare_threshold=None, autocommit=True
    )
    try:
        yield conn
    finally:
        await conn.close()


async def get_underlyings(conn) -> list[dict]:
    cur = await conn.execute(
        "select ticker, sec_type, exchange, currency, sector, has_options "
        "from underlyings where active order by ticker"
    )
    return await cur.fetchall()


async def count_rows(conn, table: str, ticker: str) -> int:
    assert table in ("daily_bars", "iv_daily")
    cur = await conn.execute(f"select count(*) as n from {table} where ticker = %s", (ticker,))
    return (await cur.fetchone())["n"]


async def upsert_bars(conn, ticker: str, bars: list[dict]) -> None:
    if not bars:
        return
    async with conn.cursor() as cur:
        await cur.executemany(
            """insert into daily_bars (ticker, date, open, high, low, close, volume)
               values (%(ticker)s, %(date)s, %(open)s, %(high)s, %(low)s, %(close)s, %(volume)s)
               on conflict (ticker, date) do update set
                 open = excluded.open, high = excluded.high, low = excluded.low,
                 close = excluded.close, volume = excluded.volume""",
            [{**b, "ticker": ticker} for b in bars],
        )


async def upsert_iv(conn, ticker: str, rows: list[tuple[date, float]]) -> None:
    if not rows:
        return
    async with conn.cursor() as cur:
        await cur.executemany(
            """insert into iv_daily (ticker, date, iv30) values (%s, %s, %s)
               on conflict (ticker, date) do update set iv30 = excluded.iv30""",
            [(ticker, d, v) for d, v in rows],
        )


async def load_closes(conn, ticker: str, n: int = 400) -> pd.Series:
    cur = await conn.execute(
        "select date, close from daily_bars where ticker = %s order by date desc limit %s",
        (ticker, n),
    )
    rows = await cur.fetchall()
    return pd.Series({r["date"]: r["close"] for r in rows}, dtype="float64").sort_index()


async def load_iv(conn, ticker: str, n: int = 300) -> pd.Series:
    cur = await conn.execute(
        "select date, iv30 from iv_daily where ticker = %s order by date desc limit %s",
        (ticker, n),
    )
    rows = await cur.fetchall()
    return pd.Series({r["date"]: r["iv30"] for r in rows}, dtype="float64").sort_index()


REGIME_COLS = [
    "ticker", "source", "spot", "iv30", "ivr", "ivp", "hv20", "hv60", "iv_hv",
    "atm_iv_front", "atm_iv_back", "front_dte", "back_dte", "term_ratio",
    "put25_iv", "call25_iv", "skew_25d", "ma50", "ma200",
    "trend", "vol_level", "vrp", "vol_bias", "structures", "notes",
]


async def insert_regime(conn, row: dict) -> None:
    data = {c: row.get(c) for c in REGIME_COLS}
    data["structures"] = Jsonb(data["structures"] or [])
    data["notes"] = Jsonb(data["notes"] or [])
    cols = ", ".join(REGIME_COLS)
    vals = ", ".join(f"%({c})s" for c in REGIME_COLS)
    await conn.execute(f"insert into regime_snapshots ({cols}) values ({vals})", data)


async def last_regime(conn, ticker: str) -> dict | None:
    cur = await conn.execute(
        "select * from regime_snapshots where ticker = %s order by captured_at desc limit 1",
        (ticker,),
    )
    return await cur.fetchone()


async def insert_market(conn, row: dict) -> None:
    await conn.execute(
        """insert into market_regime (source, vix, vix3m, vix_ratio, spy_trend, label)
           values (%(source)s, %(vix)s, %(vix3m)s, %(vix_ratio)s, %(spy_trend)s, %(label)s)""",
        row,
    )


async def last_market(conn) -> dict | None:
    cur = await conn.execute("select * from market_regime order by captured_at desc limit 1")
    return await cur.fetchone()
