"""Options Regime Engine backend.

python -m app.main                 # scheduler (long-running mode)
python -m app.main --once check    # connectivity test: IB + DB + Telegram
python -m app.main --once nightly  # manual nightly batch (initial history backfill)
python -m app.main --once intraday # manual intraday scan
"""
import argparse
import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from . import db, jobs, telegram
from .config import settings
from .ib_client import IBClient

ET = "America/New_York"  # schedule in exchange time: avoids US/EU DST mismatch
log = logging.getLogger("regime")


async def check(ibc: IBClient) -> None:
    ib = await ibc.ensure()
    print("IB: connected, serverVersion", ib.client.serverVersion())
    spy = await ibc.contract({"ticker": "SPY", "sec_type": "STK", "exchange": "SMART", "currency": "USD"})
    print("SPY live:", await ibc.live_quotes({"SPY": spy}))
    async with db.connect() as conn:
        print("DB: underlyings =", len(await db.get_underlyings(conn)))
    await telegram.send(f"<b>{telegram.TITLE}</b>: connectivity test OK")
    print("Telegram: test message sent")


async def safe(job, ibc: IBClient) -> None:
    try:
        await job(ibc)
    except Exception as e:  # noqa: BLE001
        log.exception("Job %s failed", job.__name__)
        await telegram.send(f"<b>{telegram.TITLE}</b>: job {job.__name__} failed: {type(e).__name__}: {e}")


async def run_scheduler(ibc: IBClient) -> None:
    sched = AsyncIOScheduler(timezone=ET)
    sched.add_job(safe, CronTrigger(day_of_week="mon-fri", hour=16, minute=40, timezone=ET),
                  args=[jobs.nightly, ibc], id="nightly", max_instances=1, coalesce=True,
                  misfire_grace_time=1800)
    sched.add_job(safe, CronTrigger(day_of_week="mon-fri", hour="10-15", minute="0,30", timezone=ET),
                  args=[jobs.intraday, ibc], id="intraday", max_instances=1, coalesce=True,
                  misfire_grace_time=300)
    sched.start()
    log.info("Scheduler started: nightly 16:40 ET, intraday every 30 min 10:00-15:30 ET")
    await ibc.ensure()
    await asyncio.Event().wait()


def main() -> None:
    logging.basicConfig(level=settings.log_level,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("ib_async").setLevel(logging.WARNING)
    p = argparse.ArgumentParser()
    p.add_argument("--once", choices=["check", "nightly", "intraday"])
    a = p.parse_args()
    ibc = IBClient()

    async def runner():
        try:
            if a.once == "check":
                await check(ibc)
            elif a.once == "nightly":
                await jobs.nightly(ibc)
            elif a.once == "intraday":
                await jobs.intraday(ibc)
            else:
                await run_scheduler(ibc)
        finally:
            ibc.disconnect()

    asyncio.run(runner())


if __name__ == "__main__":
    main()
