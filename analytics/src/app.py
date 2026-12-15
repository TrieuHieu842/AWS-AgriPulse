"""AWS Lambda handler for AgriPulse TV2 AnalysisEngine."""

import os
from typing import Any, Optional

from .services.digest_service import run_daily_digest
from .services.dynamo_repo import AnalyticsRepository
from .services.outbox import OutboxService
from .services.pipeline import run_region_analysis
from .services.tick_service import run_tick
from .utils.logging_utils import get_logger, log_event

logger = get_logger(__name__)


def _build_clients() -> tuple[AnalyticsRepository, OutboxService]:
    region_name = os.environ.get("AWS_REGION") or "ap-southeast-1"
    source_table = os.environ["SOURCE_TABLE_NAME"]
    config_table = os.environ["CONFIG_TABLE_NAME"]
    insights_table = os.environ["INSIGHTS_TABLE_NAME"]
    queue_url = os.environ["NOTIFICATION_QUEUE_URL"]

    repo = AnalyticsRepository(
        source_table_name=source_table,
        config_table_name=config_table,
        insights_table_name=insights_table,
        region_name=region_name,
    )
    outbox = OutboxService(
        insights_table_name=insights_table,
        queue_url=queue_url,
        region_name=region_name,
    )
    return repo, outbox


def _extract_attr_str(image: dict[str, Any], key: str) -> Optional[str]:
    val = image.get(key)
    if isinstance(val, dict):
        return val.get("S")
    if isinstance(val, str):
        return val
    return None


def _handle_stream_event(
    event: dict[str, Any],
    repo: AnalyticsRepository,
    outbox: OutboxService,
    correlation_id: Optional[str],
) -> dict[str, Any]:
    all_regions = repo.list_regions()
    by_weather_id = {
        r["weatherRegionId"]: r for r in all_regions if r.get("weatherRegionId")
    }
    by_market_id: dict[str, list[dict[str, Any]]] = {}
    for r in all_regions:
        mid = r.get("marketRegionId")
        if mid:
            by_market_id.setdefault(mid, []).append(r)

    # Group impacted regions per batch -> run analysis at most once per region per batch
    region_triggers: dict[str, dict[str, Any]] = {}
    config_changed = False

    for record in event.get("Records", []):
        if record.get("eventName") not in {"INSERT", "MODIFY"}:
            continue
        ddb = record.get("dynamodb") or {}
        new_image = ddb.get("NewImage") or {}
        pk = _extract_attr_str(new_image, "PK") or ""
        sk = _extract_attr_str(new_image, "SK") or ""
        seq = ddb.get("SequenceNumber")

        # Ignore HEALTH and SNAPSHOT# records (defense-in-depth alongside FilterCriteria)
        if sk == "HEALTH" or sk.startswith("SNAPSHOT#"):
            continue

        if pk.startswith("WEATHER#") or pk.startswith("VERIFY#"):
            parts = pk.split("#")
            rid = parts[1] if len(parts) >= 2 else None
            if rid and rid in by_weather_id:
                entry = region_triggers.setdefault(
                    rid, {"seqs": [], "triggerPriceDate": None, "suppressPriceEvents": False}
                )
                if seq:
                    entry["seqs"].append(seq)
                if pk.startswith("VERIFY#"):
                    entry["suppressPriceEvents"] = True

        elif pk.startswith("PRICE#"):
            parts = pk.split("#")
            mid = parts[1] if len(parts) >= 2 else None
            market_date = _extract_attr_str(new_image, "marketDate") or (
                sk[len("DATE#"):] if sk.startswith("DATE#") else None
            )
            for reg in by_market_id.get(mid or "", []):
                rid = reg["weatherRegionId"]
                entry = region_triggers.setdefault(
                    rid, {"seqs": [], "triggerPriceDate": None, "suppressPriceEvents": False}
                )
                if seq:
                    entry["seqs"].append(seq)
                if market_date and (
                    entry["triggerPriceDate"] is None or market_date > entry["triggerPriceDate"]
                ):
                    entry["triggerPriceDate"] = market_date

        elif pk.startswith("RULE#") or pk.startswith("RULESET#") or pk.startswith("REGION#") or pk == "REGIONS":
            config_changed = True

    if config_changed:
        for rid in by_weather_id:
            region_triggers.setdefault(
                rid, {"seqs": [], "triggerPriceDate": None, "suppressPriceEvents": True}
            )

    batch_item_failures: list[dict[str, str]] = []
    results: list[dict[str, Any]] = []

    for rid, info in region_triggers.items():
        try:
            res = run_region_analysis(
                repo,
                outbox,
                region_meta=by_weather_id[rid],
                trigger_price_date=info["triggerPriceDate"],
                suppress_price_events=info["suppressPriceEvents"],
                correlation_id=correlation_id,
            )
            results.append(res)
        except Exception as exc:
            log_event(
                logger,
                "ERROR",
                "stream_region_failed",
                "BATCH_ITEM_FAILURE",
                correlation_id=correlation_id,
                region_id=rid,
                details={"error": str(exc)},
            )
            for seq in info["seqs"]:
                batch_item_failures.append({"itemIdentifier": seq})

    return {
        "processedRegions": results,
        "batchItemFailures": batch_item_failures,
    }


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Unified Lambda entrypoint for Streams, EventBridge Scheduler (tick/digest), and rebuild."""
    correlation_id = getattr(context, "aws_request_id", None) or event.get("correlationId")
    repo, outbox = _build_clients()

    if "Records" in event:
        return _handle_stream_event(event, repo, outbox, correlation_id)

    job = event.get("job")
    if event.get("source") == "scheduler" or job in {"tick", "digest"}:
        if job == "tick":
            return run_tick(
                repo,
                outbox,
                correlation_id=correlation_id,
                force_freshness_error=bool(event.get("forceFreshnessError", False)),
            )
        if job == "digest":
            return run_daily_digest(repo, outbox, correlation_id=correlation_id)

    if job == "rebuild":
        target_region = event.get("regionId")
        regions = repo.list_regions()
        if target_region:
            regions = [r for r in regions if r.get("weatherRegionId") == target_region]
        outputs = []
        for reg in regions:
            outputs.append(
                run_region_analysis(
                    repo,
                    outbox,
                    region_meta=reg,
                    suppress_price_events=True,
                    correlation_id=correlation_id,
                )
            )
        return {"job": "rebuild", "results": outputs}

    log_event(
        logger,
        "WARNING",
        "lambda_dispatch",
        "UNKNOWN_EVENT",
        correlation_id=correlation_id,
        details={"keys": list(event.keys())},
    )
    return {"status": "ignored", "reason": "unknown_event_shape"}
