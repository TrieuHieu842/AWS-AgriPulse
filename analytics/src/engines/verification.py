"""TV2.05: Historical forecast verification metrics (Accuracy, Recall, MAE)."""

from typing import Any, Optional

from ..config.thresholds import (
    RAIN_DAY_THRESHOLD_MM,
    VERIFICATION_LEADS,
    VERIFICATION_MIN_SAMPLES,
)


def _evaluate_lead(
    records: list[dict[str, Any]],
    lead_hours: int,
    *,
    rain_threshold_mm: float = RAIN_DAY_THRESHOLD_MM,
    min_samples: int = VERIFICATION_MIN_SAMPLES,
) -> dict[str, Any]:
    valid_pairs: list[dict[str, Any]] = []
    for rec in records:
        if rec.get("leadHours") != lead_hours:
            continue
        if rec.get("status") != "VALID":
            continue
        f = rec.get("forecast") or {}
        r = rec.get("reference") or {}
        if (
            f.get("temperatureMeanC") is None
            or f.get("precipitationMm") is None
            or r.get("temperatureMeanC") is None
            or r.get("precipitationMm") is None
            or not rec.get("validDate")
        ):
            continue
        valid_pairs.append(rec)

    valid_pairs.sort(key=lambda item: item["validDate"])
    n = len(valid_pairs)

    sample_meta = valid_pairs[0] if valid_pairs else {}
    model_name = sample_meta.get("model") or "gfs_seamless"
    ref_model = sample_meta.get("referenceModel") or "era5"
    ref_source = sample_meta.get("referenceSource") or "open-meteo-historical"
    date_range = (
        {
            "startDate": valid_pairs[0]["validDate"],
            "endDate": valid_pairs[-1]["validDate"],
        }
        if valid_pairs
        else {"startDate": None, "endDate": None}
    )

    if n < min_samples:
        return {
            "leadHours": lead_hours,
            "status": "INSUFFICIENT_DATA",
            "missingReason": f"INSUFFICIENT_PAIRS ({n}/{min_samples})",
            "n": n,
            "minRequired": min_samples,
            "model": model_name,
            "referenceModel": ref_model,
            "referenceSource": ref_source,
            "rainThresholdMm": rain_threshold_mm,
            "dateRange": date_range,
            "accuracyPct": None,
            "recallPct": None,
            "maeTempC": None,
            "maeRainMm": None,
            "note": "Chưa đủ số cặp tối thiểu để công bố chỉ số đánh giá lịch sử.",
        }

    tp = tn = fp = fn = 0
    temp_abs_err = 0.0
    rain_abs_err = 0.0

    for item in valid_pairs:
        f = item["forecast"]
        r = item["reference"]
        f_rain = float(f["precipitationMm"])
        r_rain = float(r["precipitationMm"])
        f_temp = float(f["temperatureMeanC"])
        r_temp = float(r["temperatureMeanC"])

        f_is_rain = f_rain >= rain_threshold_mm
        r_is_rain = r_rain >= rain_threshold_mm

        if f_is_rain and r_is_rain:
            tp += 1
        elif (not f_is_rain) and (not r_is_rain):
            tn += 1
        elif f_is_rain and (not r_is_rain):
            fp += 1
        else:
            fn += 1

        temp_abs_err += abs(f_temp - r_temp)
        rain_abs_err += abs(f_rain - r_rain)

    accuracy_pct = round(100.0 * (tp + tn) / n, 2)
    recall_pct = round(100.0 * tp / (tp + fn), 2) if (tp + fn) > 0 else None
    mae_temp = round(temp_abs_err / n, 2)
    mae_rain = round(rain_abs_err / n, 2)

    return {
        "leadHours": lead_hours,
        "status": "VALID",
        "missingReason": None,
        "n": n,
        "minRequired": min_samples,
        "model": model_name,
        "referenceModel": ref_model,
        "referenceSource": ref_source,
        "rainThresholdMm": rain_threshold_mm,
        "dateRange": date_range,
        "confusionMatrix": {"tp": tp, "tn": tn, "fp": fp, "fn": fn},
        "accuracyPct": accuracy_pct,
        "recallPct": recall_pct,
        "recallNote": "Không có ngày mưa tham chiếu trong kỳ" if recall_pct is None else None,
        "maeTempC": mae_temp,
        "maeRainMm": mae_rain,
        "note": "Chỉ số đánh giá lịch sử so với tái phân tích ERA5; không phải xác suất dự báo hôm nay.",
    }


def evaluate_verification(
    verification_records: list[dict[str, Any]],
    *,
    leads: tuple[int, ...] = VERIFICATION_LEADS,
    rain_threshold_mm: float = RAIN_DAY_THRESHOLD_MM,
    min_samples: int = VERIFICATION_MIN_SAMPLES,
) -> dict[str, Any]:
    """Compute verification metrics per lead horizon (24h, 48h, 72h)."""
    results = {}
    for lead in leads:
        results[str(lead)] = _evaluate_lead(
            verification_records,
            lead,
            rain_threshold_mm=rain_threshold_mm,
            min_samples=min_samples,
        )
    return {
        "leads": results,
        "rainThresholdMm": rain_threshold_mm,
        "minSamples": min_samples,
    }
