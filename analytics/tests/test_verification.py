"""Tests for TV2.05 verification (Accuracy, Recall, MAE, dry season null Recall, <30 pairs T10)."""

from src.engines.verification import evaluate_verification


def _make_pairs(count: int, f_rain: float, r_rain: float, lead: int = 24):
    return [
        {
            "leadHours": lead,
            "status": "VALID",
            "model": "gfs_seamless",
            "referenceModel": "era5",
            "referenceSource": "open-meteo-historical",
            "validDate": f"2026-10-{i + 1:02d}" if i < 31 else f"2026-11-{i - 30:02d}",
            "forecast": {"temperatureMeanC": 25.0, "precipitationMm": f_rain},
            "reference": {"temperatureMeanC": 26.0, "precipitationMm": r_rain},
        }
        for i in range(count)
    ]


def test_dry_season_recall_is_null_t10():
    # 30 dry pairs (0 rain days in reference -> TP+FN == 0 -> Recall must be null)
    pairs = _make_pairs(30, f_rain=0.0, r_rain=0.0, lead=24)
    res = evaluate_verification(pairs)
    lead24 = res["leads"]["24"]

    assert lead24["status"] == "VALID"
    assert lead24["accuracyPct"] == 100.0
    assert lead24["recallPct"] is None
    assert lead24["maeTempC"] == 1.0
    assert lead24["maeRainMm"] == 0.0


def test_insufficient_pairs_below_30_withheld_t10():
    pairs = _make_pairs(15, f_rain=2.0, r_rain=2.0, lead=48)
    res = evaluate_verification(pairs)
    lead48 = res["leads"]["48"]

    assert lead48["status"] == "INSUFFICIENT_DATA"
    assert lead48["accuracyPct"] is None
    assert lead48["recallPct"] is None
    assert lead48["n"] == 15
