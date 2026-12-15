
import json
import logging
import os
import time

from pathlib import Path

from .collectors.current import collect_current
from .collectors.forecast import collect_forecast
from .collectors.historical import collect_historical
from .collectors.verification import collect_verification

from .collectors.price import (
    collect_all_prices,
    CHO_CAPHE_URLS,
    SERIES_ID
)

from .services.dynamodb import DynamoDBService

from .services.monitoring import (
    log_event,
    emit_job_metrics,
    emit_heartbeat,
)

from .utils.schema import (
    utc_now,
    price_pk,
    weather_pk,
    verification_pk
)


logger = logging.getLogger()
logger.setLevel(logging.INFO)


# ==================================================
# 1. CONFIGURATION
# ==================================================

BASE_DIR = Path(__file__).resolve().parent

REGIONS_FILE = BASE_DIR / "config" / "regions.json"

SUPPORTED_JOBS = {
    "current",
    "forecast",
    "historical",
    "verification",
    "price"
}

DEFAULT_HISTORY_DAYS = 7

VERIFICATION_MODEL = "gfs_seamless"

LEAD_HOURS = [24, 48, 72]

WRITE_RESULTS = [
    "WRITTEN",
    "UNCHANGED",
    "STALE",
    "INVALID_REPLACEMENT",
    "FIXTURE_CONFLICT",
    "FAILED"
]


# ==================================================
# 2. CONFIGURATION LOADING
# ==================================================

def load_regions():
    with REGIONS_FILE.open(
        encoding="utf-8"
    ) as file:

        regions = json.load(file)

    if not isinstance(regions, list) or not regions:
        raise ValueError("Invalid region configuration")

    ids = [
        region["weatherRegionId"]
        for region in regions
    ]

    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate weather region")

    return regions


def validate_event(event):
    if not isinstance(event, dict):
        raise ValueError("Event must be an object")

    job = event.get("job")

    if job not in SUPPORTED_JOBS:
        raise ValueError(
            f"Unsupported job: {job}"
        )

    days = event.get(
        "days",
        DEFAULT_HISTORY_DAYS
    )

    if "days" in event and job not in {
        "historical",
        "verification"
    }:
        raise ValueError(
            "days is only supported for historical "
            "and verification jobs"
        )

    if type(days) is not int or not 1 <= days <= 60:
        raise ValueError(
            "days must be between 1 and 60"
        )

    return job, days


# ==================================================
# 3. JOB SUMMARY
# ==================================================

def create_summary(job):
    summary = {
        "job": job,
        "status": "RUNNING",
        "startedAt": utc_now(),
        "collected": 0,
        "successfulTargets": 0,
        "failedTargets": 0,
        "errors": []
    }

    for result in WRITE_RESULTS:
        summary[result] = 0

    return summary


def merge_results(summary, results):
    for result in WRITE_RESULTS:
        summary[result] += results.get(result, 0)


def add_error(summary, target, error):
    summary["errors"].append({
        "target": target,
        "error": str(error)[:500]
    })

    log_event(
        logging.ERROR,
        "TARGET_FAILED",
        job=summary["job"],
        target=target,
        error=str(error)[:500]
    )


# ==================================================
# 4. HEALTH KEY GENERATION
# ==================================================

def get_health_keys(job, region_id):
    if job == "price":
        return [
            price_pk(region_id, SERIES_ID)
        ]

    if job == "current":
        return [
            weather_pk(region_id, "CURRENT")
        ]

    if job == "forecast":
        return [
            weather_pk(region_id, "FORECAST")
        ]

    if job == "historical":
        return [
            weather_pk(region_id, "REANALYSIS")
        ]

    if job == "verification":
        return [
            verification_pk(
                region_id,
                VERIFICATION_MODEL,
                lead
            )
            for lead in LEAD_HOURS
        ]

    raise ValueError(f"Unknown job: {job}")


def get_source_name(job):
    sources = {
        "price": "chocaphe.vn",
        "current": "open-meteo",
        "forecast": "open-meteo",
        "historical": "open-meteo",
        "verification": "open-meteo-previous-runs"
    }

    return sources[job]


def update_target_health(
    service,
    job,
    target,
    success,
    attempted_at,
    error=None
):
    keys = get_health_keys(job, target)

    for pk in keys:
        service.update_health(
            pk=pk,
            source=get_source_name(job),
            success=success,
            error=error,
            attempted_at=attempted_at
        )


# ==================================================
# 5. COLLECTOR ROUTING
# ==================================================

def collect_region(job, region, days):
    if job == "current":
        return [collect_current(region)]

    if job == "forecast":
        return [collect_forecast(region)]

    if job == "historical":
        return collect_historical(
            region,
            days=days
        )

    if job == "verification":
        return collect_verification(
            region,
            days=days
        )

    raise ValueError(
        f"Unsupported regional job: {job}"
    )


# ==================================================
# 6. SAVE TARGET DATA
# ==================================================

def process_target(
    service,
    job,
    target,
    records,
    summary,
    attempted_at
):
    if not records:
        raise RuntimeError("No records collected")

    summary["collected"] += len(records)

    results = service.save_records(records)

    merge_results(summary, results)

    failed = (
        results["FAILED"]
        + results["FIXTURE_CONFLICT"]
    )

    accepted = (
        results["WRITTEN"]
        + results["UNCHANGED"]
    )

    if failed:
        raise RuntimeError(
            f"{failed} records failed persistence"
        )

    if accepted == 0:
        raise RuntimeError(
            "No current or unchanged records accepted"
        )

    update_target_health(
        service=service,
        job=job,
        target=target,
        success=True,
        attempted_at=attempted_at
    )

    summary["successfulTargets"] += 1

    log_event(
        logging.INFO,
        "TARGET_SUCCESS",
        job=job,
        target=target,
        collected=len(records),
        written=results["WRITTEN"],
        unchanged=results["UNCHANGED"],
        stale=results["STALE"],
        invalidReplacement=results[
            "INVALID_REPLACEMENT"
        ]
    )


def handle_target_failure(
    service,
    job,
    target,
    error,
    summary,
    attempted_at
):
    summary["failedTargets"] += 1

    add_error(
        summary,
        target,
        error
    )

    try:
        update_target_health(
            service=service,
            job=job,
            target=target,
            success=False,
            attempted_at=attempted_at,
            error=error
        )

    except Exception as health_error:
        add_error(
            summary,
            target,
            f"HEALTH update failed: {health_error}"
        )


# ==================================================
# 7. WEATHER JOB EXECUTION
# ==================================================

def run_weather_job(
    service,
    job,
    days,
    summary
):
    regions = load_regions()

    for region in regions:
        target = region["weatherRegionId"]

        attempted_at = utc_now()

        try:
            records = collect_region(
                job,
                region,
                days
            )

            process_target(
                service=service,
                job=job,
                target=target,
                records=records,
                summary=summary,
                attempted_at=attempted_at
            )

        except Exception as error:
            handle_target_failure(
                service=service,
                job=job,
                target=target,
                error=error,
                summary=summary,
                attempted_at=attempted_at
            )


# ==================================================
# 8. PRICE JOB EXECUTION
# ==================================================

def run_price_job(service, summary):
    # Keep scheduled collection disabled until
    # permission to reuse source data is confirmed.
    if os.environ.get(
        "PRICE_COLLECTION_ENABLED",
        "false"
    ).lower() != "true":

        raise RuntimeError(
            "Automatic price collection is disabled"
        )

    attempted_at = utc_now()

    records, errors = collect_all_prices()

    for target in CHO_CAPHE_URLS:

        try:
            if target in errors:
                raise RuntimeError(errors[target])

            group = [
                record for record in records
                if record["marketRegionId"] == target
            ]

            process_target(
                service=service,
                job="price",
                target=target,
                records=group,
                summary=summary,
                attempted_at=attempted_at
            )

        except Exception as error:
            handle_target_failure(
                service=service,
                job="price",
                target=target,
                error=error,
                summary=summary,
                attempted_at=attempted_at
            )


# ==================================================
# 9. JOB EXECUTION
# ==================================================

def execute_job(event, service):
    job, days = validate_event(event)

    summary = create_summary(job)

    start = time.monotonic()

    log_event(
        logging.INFO,
        "JOB_STARTED",
        job=job
    )

    try:
        if job == "price":
            run_price_job(
                service,
                summary
            )

        else:
            run_weather_job(
                service,
                job,
                days,
                summary
            )

    except Exception as error:
        add_error(
            summary,
            "JOB",
            error
        )

        summary["status"] = "FAILED"

    else:
        if summary["failedTargets"] == 0:
            summary["status"] = "SUCCESS"

        elif summary["successfulTargets"] > 0:
            summary["status"] = "PARTIAL_FAILURE"

        else:
            summary["status"] = "FAILED"

    duration_ms = int(
        (time.monotonic() - start) * 1000
    )

    summary["finishedAt"] = utc_now()
    summary["durationMs"] = duration_ms

    emit_job_metrics(
        job,
        summary,
        duration_ms
    )

    log_event(
        logging.INFO,
        "JOB_FINISHED",
        **summary
    )
    emit_heartbeat(job, summary)
    return summary


# ==================================================
# 10. AWS LAMBDA ENTRY POINT
# ==================================================

def lambda_handler(event, context):
    validate_event(event)

    service = DynamoDBService(
        allow_fixtures=False
    )

    summary = execute_job(
        event,
        service
    )

    if summary["status"] != "SUCCESS":
        raise RuntimeError(
            f"Job {summary['job']} finished with "
            f"{summary['status']}"
        )

    return summary
