
import json
import logging
import time



logger = logging.getLogger(__name__)

NAMESPACE = "AgriPulse/DataCollector"


def log_event(level, event_name, **fields):
    payload = {
        "event": event_name,
        **fields
    }

    logger.log(
        level,
        json.dumps(
            payload,
            ensure_ascii=False,
            default=str
        )
    )


def emit_metrics(job, metrics):
    definitions = []

    for name in metrics:
        unit = (
            "Milliseconds"
            if name == "DurationMs"
            else "Count"
        )

        definitions.append({
            "Name": name,
            "Unit": unit
        })

    payload = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": NAMESPACE,
                    "Dimensions": [["Job"]],
                    "Metrics": definitions
                }
            ]
        },
        "Job": job,
        **metrics
    }

    print(json.dumps(payload))


def emit_job_metrics(job, summary, duration_ms):
    log_event(
        logging.INFO,
        "JOB_METRICS",
        job=job,
        durationMs=duration_ms,
        summary=summary
    )
def emit_heartbeat(job: str, summary: dict) -> None:
    """
    Emit a heartbeat only when the entire collection job succeeds.
    """

    if summary.get("status") != "SUCCESS":
        return

    if summary.get("failedTargets", 0) != 0:
        return

    expected_targets = {
        "current": 5,
        "forecast": 5,
        "historical": 5,
        "verification": 5,
        "price": 4,
    }

    expected = expected_targets.get(job)

    if expected is None:
        return

    if summary.get("successfulTargets", 0) != expected:
        return

    if summary.get("FAILED", 0) != 0:
        return

    if summary.get("FIXTURE_CONFLICT", 0) != 0:
        return

    print(
        f"HEARTBEAT {job} SUCCESS",
        flush=True
    )

