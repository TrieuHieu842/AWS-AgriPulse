"""Tests for TV2.08 Outbox transaction, SQS crash recovery, 2-step Tick, and version guard (T09, T11, T17)."""

from datetime import datetime, timedelta, timezone

import pytest

from src.services.dynamo_repo import AnalyticsRepository, VersionConflictError
from src.services.outbox import OutboxService
from src.services.tick_service import run_tick
from src.utils.decimal_json import to_dynamodb


def test_outbox_crash_between_transaction_and_sqs_recovered_by_tick_t11(moto_infra, monkeypatch):
    repo = AnalyticsRepository(
        source_table_name=moto_infra["source_table"].name,
        config_table_name=moto_infra["config_table"].name,
        insights_table_name=moto_infra["insights_table"].name,
    )
    outbox = OutboxService(
        insights_table_name=moto_infra["insights_table"].name,
        queue_url=moto_infra["queue_url"],
    )

    now = datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc)
    res = repo.save_insight_and_outbox(
        region_id="dl-bmt",
        insight_payload={"status": "FRESH", "advice": []},
        previous_insight=None,
        outbox_event={
            "eventId": "dl-bmt:DIGEST:2026-12-08",
            "type": "DIGEST",
            "isFixture": True,
            "payload": {"message": "Bản tin sáng"},
        },
        now=now,
    )
    assert res["outcome"] == "WRITTEN"
    assert res["outboxItem"]["outboxStatus"] == "PENDING"

    # Simulate SQS send failure on first dispatch
    original_send = outbox.sqs.send_message
    def fail_send(**kwargs):
        raise RuntimeError("Simulated SQS outage")

    monkeypatch.setattr(outbox.sqs, "send_message", fail_send)
    first_status = outbox.dispatch_event(res["outboxItem"], now=now)
    assert first_status == "PENDING"

    # Restore SQS and run 2-step tick with forced Step 1 error (T17) -> Step 2 MUST still recover!
    monkeypatch.setattr(outbox.sqs, "send_message", original_send)
    tick_res = run_tick(
        repo,
        outbox,
        now=now + timedelta(minutes=15),
        force_freshness_error=True,
    )
    assert len(tick_res["step1Freshness"]["errors"]) == 1
    assert tick_res["step2Recovery"]["queued"] == 1

    alert_item = repo.get_alert_item("dl-bmt", "dl-bmt:DIGEST:2026-12-08")
    assert alert_item["outboxStatus"] == "QUEUED"
    assert "outboxPk" not in alert_item  # Removed from OutboxIndex GSI

    msgs = moto_infra["sqs"].receive_message(QueueUrl=moto_infra["queue_url"], MaxNumberOfMessages=5)
    assert len(msgs.get("Messages", [])) == 1


def test_conditional_write_blocks_version_rollback_t09(moto_infra):
    repo = AnalyticsRepository(
        source_table_name=moto_infra["source_table"].name,
        config_table_name=moto_infra["config_table"].name,
        insights_table_name=moto_infra["insights_table"].name,
    )
    now = datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc)

    repo.save_insight_and_outbox(
        region_id="dl-bmt",
        insight_payload={"status": "FRESH", "advice": [{"ruleId": "R1"}]},
        previous_insight=None,
        now=now,
    )
    # Concurrent writer bumps version to 2
    v1 = repo.get_latest_insight("dl-bmt")
    repo.save_insight_and_outbox(
        region_id="dl-bmt",
        insight_payload={"status": "STALE", "advice": [{"ruleId": "R2"}]},
        previous_insight=v1,
        now=now + timedelta(minutes=1),
    )

    # Stale worker holding old v1 attempts write -> blocked by TransactionCanceledException!
    with pytest.raises(VersionConflictError):
        repo.save_insight_and_outbox(
            region_id="dl-bmt",
            insight_payload={"status": "FRESH", "advice": [{"ruleId": "R3"}]},
            previous_insight=v1,
            now=now + timedelta(minutes=2),
        )


def test_outbox_expires_and_marks_terminal_without_resending(moto_infra):
    repo = AnalyticsRepository(
        source_table_name=moto_infra["source_table"].name,
        config_table_name=moto_infra["config_table"].name,
        insights_table_name=moto_infra["insights_table"].name,
    )
    outbox = OutboxService(
        insights_table_name=moto_infra["insights_table"].name,
        queue_url=moto_infra["queue_url"],
    )
    created_at = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)
    repo.save_outbox_only(
        region_id="dl-bh",
        insight_version=1,
        outbox_event={
            "eventId": "dl-bh:CORRECTION:1",
            "type": "CORRECTION",
            "expiresAt": "2026-12-08T01:00:00Z",
            "payload": {"message": "Expired"},
        },
        now=created_at,
    )

    rec = outbox.recover_pending(now=datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc))
    assert rec["expired"] == 1
    assert rec["queued"] == 0
    assert repo.get_alert_item("dl-bh", "dl-bh:CORRECTION:1")["outboxStatus"] == "EXPIRED"
