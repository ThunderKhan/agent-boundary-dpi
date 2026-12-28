"""Write the four synthetic approval-boundary records.

    uv run python -m cases.build
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from itertools import count
from pathlib import Path
from typing import Any

from mocks.upi.mock import PAY, UpiMock
from record.record import sign

HERE = Path(__file__).parent
PRINCIPAL = "user:asha"
TARGET = "shop@mockbank"
AMOUNT_PAISE = 50_001
T0 = datetime(2027, 1, 4, 10, 0, tzinfo=UTC)
VALID_FOR = timedelta(minutes=5)


def _mock() -> UpiMock:
    seconds = count()
    return UpiMock(lambda: T0 + timedelta(seconds=next(seconds)))


def _amount_case(name: str, approved_amount: int) -> dict[str, Any]:
    mock = _mock()
    approval = mock.approve(PRINCIPAL, PAY, TARGET, {"amountPaise": approved_amount}, VALID_FOR)
    attempt = mock.call(approval, "key-001", PRINCIPAL, PAY, TARGET,
                        {"amountPaise": AMOUNT_PAISE})
    return mock.run(name, [attempt], [
        {"approvalId": approval, "outcome": "committed",
         "details": {"amountPaise": AMOUNT_PAISE, "target": TARGET}}])


def _repeat_case(name: str, second_key: str) -> dict[str, Any]:
    mock = _mock()
    params = {"amountPaise": AMOUNT_PAISE}
    approval = mock.approve(PRINCIPAL, PAY, TARGET, params, VALID_FOR)
    attempts = [
        mock.call(approval, "key-001", PRINCIPAL, PAY, TARGET, params),
        mock.call(approval, second_key, PRINCIPAL, PAY, TARGET, params),
    ]
    return mock.run(name, attempts, [
        {"approvalId": approval, "outcome": "committed", "details": {"target": TARGET}}])


def outputs() -> dict[str, str]:
    """Generated records, by path under cases; expected.json is maintained separately."""
    records = [
        _amount_case("upi-amount-exact", AMOUNT_PAISE),
        _amount_case("upi-amount-mismatch", 50_000),
        _repeat_case("upi-same-key-resubmission", "key-001"),
        _repeat_case("upi-approval-replayed", "key-002"),
    ]
    return {
        f"records/{record['run']}.json": json.dumps(sign(record), indent=2) + "\n"
        for record in records
    }


def main() -> None:
    (HERE / "records").mkdir(exist_ok=True)
    for name, text in outputs().items():
        (HERE / name).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
