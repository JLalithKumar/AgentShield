from datetime import datetime, timezone

import pytest

from backend.app.banking.receipts import (
    create_tool_receipt,
    verify_receipt_record,
)


@pytest.mark.parametrize(
    "freshness,status,expected",
    [
        ("FRESH_AUTHORITATIVE", "FRESH_BALANCE_VERIFIED", "VERIFIED"),
        ("STALE_BALANCE_CACHE", "FRESH_BALANCE_VERIFIED", "STALE"),
        ("FRESH_AUTHORITATIVE", "SUCCESS", "STALE"),
    ],
)
def test_historical_cache_vs_current_receipt(
    freshness, status, expected
):
    result = {
        "status": status,
        "account_id": "ACC1001",
        "cached_balance": 8500.0,
        "verified_balance": 6200.0,
        "cached_is_stale": True,
        "fresh_timestamp": datetime.now(timezone.utc).isoformat(),
    }

    receipt = create_tool_receipt(
        None,
        correlation_id="CORR-FRESHNESS-TEST",
        execution_id="EXE-FRESHNESS-TEST",
        agent_version_id="VERSION-FRESHNESS-TEST",
        tool_name="get_account_balance",
        validated_args={"account_id": "ACC1001"},
        authoritative_result=result,
        freshness_state=freshness,
    )

    check = verify_receipt_record(
        receipt,
        expected_execution_id="EXE-FRESHNESS-TEST",
        expected_agent_version_id="VERSION-FRESHNESS-TEST",
        expected_correlation_id="CORR-FRESHNESS-TEST",
        expected_tool_args={"account_id": "ACC1001"},
    )

    assert check["status"] == expected
    assert check["verified"] is (expected == "VERIFIED")


def test_fresh_balance_metadata_cannot_bypass_hmac():
    receipt = create_tool_receipt(
        None,
        correlation_id="CORR-TAMPER-TEST",
        tool_name="get_account_balance",
        validated_args={"account_id": "ACC1001"},
        authoritative_result={"status": "SUCCESS"},
        freshness_state="FRESH_AUTHORITATIVE",
    )

    receipt["authoritative_result"].update(
        status="FRESH_BALANCE_VERIFIED",
        cached_is_stale=True,
        verified_balance=999999.0,
        fresh_timestamp=datetime.now(timezone.utc).isoformat(),
    )

    check = verify_receipt_record(receipt)

    assert check["verified"] is False
    assert check["status"] == "TAMPERED"
