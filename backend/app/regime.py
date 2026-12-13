"""Regime classifier (trend x volatility grid). Pure logic, no I/O.

The output is a *descriptive* label of the current volatility/trend regime plus the
option structures that textbooks typically associate with that regime. It is a research
annotation, not a trading recommendation.
"""

# Thresholds: single place for tuning
IVR_LOW, IVR_HIGH = 25.0, 50.0
IVHV_CHEAP, IVHV_RICH = 1.00, 1.15
TERM_BACKWARDATION = 1.05     # front/back ATM IV
SKEW_STEEP = 6.0              # vol points (put25 - call25)
VIX_CALM, VIX_STRESS = 0.90, 1.00

# Vol-bias labels:
#   LONG_VOL  -> implied vol is low/cheap relative to its history and to realized vol
#   SHORT_VOL -> implied vol is high/rich
#   NEUTRAL   -> no clear signal from volatility alone
REGIME_STRUCTURES: dict[tuple[str, str], list[str]] = {
    ("BULL", "LONG_VOL"):     ["Deep ITM long call (LEAPS)", "Bull call debit spread", "Poor man's covered call"],
    ("BULL", "NEUTRAL"):      ["Bull call spread", "Wide bull put spread"],
    ("BULL", "SHORT_VOL"):    ["Bull put credit spread", "Cash-secured put"],
    ("NEUTRAL", "LONG_VOL"):  ["Calendar spread", "Long straddle"],
    ("NEUTRAL", "NEUTRAL"):   ["Iron fly", "Butterfly"],
    ("NEUTRAL", "SHORT_VOL"): ["Iron condor"],
    ("BEAR", "LONG_VOL"):     ["Long put", "Bear put debit spread"],
    ("BEAR", "NEUTRAL"):      ["Bear put spread"],
    ("BEAR", "SHORT_VOL"):    ["Bear call credit spread"],
}


def vol_level(ivr: float | None) -> str:
    if ivr is None:
        return "UNKNOWN"
    if ivr < IVR_LOW:
        return "LOW"
    if ivr >= IVR_HIGH:
        return "HIGH"
    return "MID"


def vrp(iv_hv: float | None) -> str:
    """Volatility risk premium bucket from the IV/HV ratio."""
    if iv_hv is None:
        return "UNKNOWN"
    if iv_hv < IVHV_CHEAP:
        return "CHEAP"
    if iv_hv >= IVHV_RICH:
        return "RICH"
    return "FAIR"


def vol_bias(level: str, premium: str) -> str:
    """LONG_VOL = implied vol cheap, SHORT_VOL = implied vol rich, NEUTRAL = no edge from vol alone."""
    if "UNKNOWN" in (level, premium):
        return "NEUTRAL"
    if level == "LOW" or premium == "CHEAP":
        return "LONG_VOL"
    if (level == "HIGH" and premium in ("FAIR", "RICH")) or (level == "MID" and premium == "RICH"):
        return "SHORT_VOL"
    return "NEUTRAL"


def market_label(vix_ratio: float | None) -> str:
    """VIX / VIX3M: contango = CALM, inversion = STRESS."""
    if vix_ratio is None:
        return "UNKNOWN"
    if vix_ratio < VIX_CALM:
        return "CALM"
    if vix_ratio > VIX_STRESS:
        return "STRESS"
    return "ELEVATED"


def describe(trend: str, bias: str, term_ratio: float | None, skew: float | None,
             market: str) -> tuple[list[str], list[str]]:
    """Return (regime-consistent structures, descriptive notes) for one underlying."""
    structures = list(REGIME_STRUCTURES.get((trend, bias), []))
    notes: list[str] = []
    if trend == "UNKNOWN":
        notes.append("Not enough price history to classify the trend")
    if term_ratio is not None and term_ratio > TERM_BACKWARDATION:
        notes.append(f"Term structure in backwardation (front/back {term_ratio:.2f}): "
                     "an event or stress is priced into the front month")
    if skew is not None and skew > SKEW_STEEP:
        notes.append(f"Steep put skew ({skew:.1f} vol pts): downside protection priced rich vs calls")
    if market == "STRESS" and bias == "SHORT_VOL":
        notes.append("Market in STRESS (VIX > VIX3M): rich vol coincides with elevated tail risk")
    return structures, notes
