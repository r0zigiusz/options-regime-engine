"""Telegram delivery + report formatting."""
import html
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from .config import settings

log = logging.getLogger(__name__)
MAX_LEN = 3800  # Telegram limit is 4096; keep a margin
TITLE = "Options Regime Engine"


async def send(text: str) -> None:
    if not settings.telegram_token or not settings.telegram_chat_id:
        log.info("Telegram not configured, report:\n%s", text)
        return
    url = f"https://api.telegram.org/bot{settings.telegram_token}/sendMessage"
    chunks, buf = [], ""
    for line in text.split("\n"):
        if len(buf) + len(line) + 1 > MAX_LEN:
            chunks.append(buf)
            buf = ""
        buf += line + "\n"
    if buf.strip():
        chunks.append(buf)
    async with httpx.AsyncClient(timeout=20) as client:
        for ch in chunks:
            r = await client.post(url, json={"chat_id": settings.telegram_chat_id, "text": ch,
                                             "parse_mode": "HTML", "disable_web_page_preview": True})
            if r.status_code != 200:
                log.error("Telegram %s: %s", r.status_code, r.text[:300])


def _f(x, fmt: str = "{:.0f}", dash: str = "-") -> str:
    return dash if x is None else fmt.format(x)


def _now() -> str:
    return datetime.now(ZoneInfo(settings.app_tz)).strftime("%Y-%m-%d %H:%M %Z")


def market_block(m: dict) -> str:
    return (f"<b>Market</b>: {m.get('label')} | VIX {_f(m.get('vix'), '{:.2f}')} / "
            f"VIX3M {_f(m.get('vix3m'), '{:.2f}')} (ratio {_f(m.get('vix_ratio'), '{:.2f}')}) | "
            f"SPY trend {m.get('spy_trend')}")


def full_report(m: dict, rows: list[dict], title: str = "Regime report") -> str:
    out = [f"<b>{TITLE} · {title}</b> · {_now()}", market_block(m), ""]
    table = ["TICK  TRND  IVR IV/HV TERM SKEW BIAS"]
    for r in sorted(rows, key=lambda r: (r.get("ivr") is None, -(r.get("ivr") or 0))):
        table.append(
            f"{r['ticker']:<5} {str(r.get('trend'))[:4]:<4} {_f(r.get('ivr')):>4} "
            f"{_f(r.get('iv_hv'), '{:.2f}'):>5} {_f(r.get('term_ratio'), '{:.2f}'):>4} "
            f"{_f(r.get('skew_25d'), '{:.1f}'):>4} {str(r.get('vol_bias'))[:5]}"
        )
    out.append("<pre>" + html.escape("\n".join(table)) + "</pre>")

    for bias, label in (("SHORT_VOL", "Rich implied vol"), ("LONG_VOL", "Cheap implied vol")):
        sel = [r for r in rows if r.get("vol_bias") == bias and r.get("structures")]
        if sel:
            out.append(f"<b>{label}</b> (regime-consistent structures)")
            for r in sel:
                out.append(f"• <b>{r['ticker']}</b> ({r.get('trend')}): " + ", ".join(r["structures"]))
    notes = [(r["ticker"], n) for r in rows for n in (r.get("notes") or [])]
    if notes:
        out.append("")
        out.append("<b>Notes</b>")
        out += [f"• {t}: {html.escape(n)}" for t, n in notes]
    out.append("")
    out.append("<i>Descriptive research output, not investment advice.</i>")
    return "\n".join(out)


def change_report(m: dict, changes: list[str]) -> str:
    return "\n".join([f"<b>{TITLE} · Regime change</b> · {_now()}", market_block(m), ""]
                     + [f"• {html.escape(c)}" for c in changes])
