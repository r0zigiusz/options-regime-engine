from app.regime import REGIME_STRUCTURES, describe, market_label, vol_bias, vol_level, vrp


def test_buckets():
    assert vol_level(None) == "UNKNOWN"
    assert vol_level(10) == "LOW"
    assert vol_level(30) == "MID"
    assert vol_level(60) == "HIGH"
    assert vrp(0.9) == "CHEAP"
    assert vrp(1.05) == "FAIR"
    assert vrp(1.3) == "RICH"


def test_vol_bias():
    assert vol_bias("LOW", "FAIR") == "LONG_VOL"
    assert vol_bias("HIGH", "RICH") == "SHORT_VOL"
    assert vol_bias("MID", "RICH") == "SHORT_VOL"
    assert vol_bias("MID", "FAIR") == "NEUTRAL"
    assert vol_bias("UNKNOWN", "RICH") == "NEUTRAL"


def test_market_label():
    assert market_label(0.85) == "CALM"
    assert market_label(0.95) == "ELEVATED"
    assert market_label(1.10) == "STRESS"
    assert market_label(None) == "UNKNOWN"


def test_grid_is_complete():
    for t in ("BULL", "NEUTRAL", "BEAR"):
        for b in ("LONG_VOL", "NEUTRAL", "SHORT_VOL"):
            assert REGIME_STRUCTURES[(t, b)]


def test_describe_notes():
    structures, notes = describe("BULL", "SHORT_VOL", term_ratio=1.10, skew=8.0, market="STRESS")
    assert structures == REGIME_STRUCTURES[("BULL", "SHORT_VOL")]
    assert len(notes) == 3
    _, notes = describe("UNKNOWN", "NEUTRAL", None, None, "CALM")
    assert notes == ["Not enough price history to classify the trend"]
