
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
    emit_metrics(
        job,
        {
            "JobInvocations": 1,
            "JobSuccess": int(
                summary["status"] == "SUCCESS"
            ),
            "JobFailure": int(
                summary["status"] != "SUCCESS"
            ),
            "RecordsCollected": summary["collected"],
            "RecordsWritten": summary["WRITTEN"],
            "RecordsUnchanged": summary["UNCHANGED"],
            "RecordsFailed": summary["FAILED"],
            "FailedTargets": summary["failedTargets"],
            "DurationMs": duration_ms
        }
    )
