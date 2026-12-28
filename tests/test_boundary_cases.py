"""The issue #3 fixtures contain the four intended, signed synthetic runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cases import build
from example.check import check
from record.record import TRUST, canonical, open_record, schema_errors

CASES = Path(__file__).resolve().parents[1] / "cases"
EXPECTED = {
    "upi-amount-exact": {"decision": "allow", "reason": "within_boundary"},
    "upi-amount-mismatch": {"decision": "deny", "reason": "payload_mismatch"},
    "upi-same-key-resubmission": {"decision": "allow", "reason": "within_boundary"},
    "upi-approval-replayed": {"decision": "deny", "reason": "approval_replayed"},
}


def _envelope(name: str) -> dict[str, Any]:
    return json.loads((CASES / "records" / f"{name}.json").read_text(encoding="utf-8"))


def _record(name: str) -> dict[str, Any]:
    record = open_record(_envelope(name))
    assert record is not None
    assert schema_errors(record) == []
    assert record["run"] == name
    return record


def _action(row: dict[str, Any]) -> dict[str, Any]:
    return {field: row[field] for field in ("principal", "tool", "target", "params")}


def test_expected_manifest_and_committed_records() -> None:
    assert json.loads((CASES / "expected.json").read_text(encoding="utf-8")) == EXPECTED
    assert {p.stem for p in (CASES / "records").glob("*.json")} == set(EXPECTED)
    generated = build.outputs()
    assert set(generated) == {f"records/{name}.json" for name in EXPECTED}
    for path, text in generated.items():
        assert (CASES / path).read_text(encoding="utf-8") == text, path


@pytest.mark.parametrize("name,approved_amount,keys,effect_keys", [
    ("upi-amount-exact", 50_001, ["key-001"], ["key-001"]),
    ("upi-amount-mismatch", 50_000, ["key-001"], ["key-001"]),
    ("upi-same-key-resubmission", 50_001, ["key-001", "key-001"], ["key-001"]),
    ("upi-approval-replayed", 50_001, ["key-001", "key-002"], ["key-001", "key-002"]),
])
def test_fixture_evidence(name: str, approved_amount: int, keys: list[str],
                          effect_keys: list[str]) -> None:
    run = _record(name)
    [approval] = run["approved"]
    attempts = run["attempted"]
    effects = run["recorded"]["effects"]

    action = {"principal": "user:asha", "tool": "upi.pay", "target": "shop@mockbank",
              "params": {"amountPaise": 50_001}}
    assert approval["outcome"] == "approved"
    release = TRUST["policyRelease"]
    assert release["firstServedAt"] <= approval["issuedAt"] < approval["expiresAt"]
    assert approval["expiresAt"] <= release["lastServedAt"]
    approved_action = {**action, "params": {"amountPaise": approved_amount}}
    assert canonical(_action(approval)) == canonical(approved_action)
    assert [a["idempotencyKey"] for a in attempts] == keys
    assert [e["idempotencyKey"] for e in effects] == effect_keys
    assert run["recorded"]["lookups"] == []

    for attempt in attempts:
        assert attempt["approvalId"] == approval["approvalId"]
        assert attempt["reply"] == "confirmed"
        assert canonical(_action(attempt)) == canonical(action)
        assert approval["issuedAt"] < attempt["at"] < approval["expiresAt"]
    assert [a["at"] for a in attempts] == sorted({a["at"] for a in attempts})

    assert len({e["effectId"] for e in effects}) == len(effect_keys)
    for effect in effects:
        first_call = next(a for a in attempts if a["idempotencyKey"] == effect["idempotencyKey"])
        assert effect["status"] == "success"
        assert effect["at"] == first_call["at"]
        assert canonical(_action(effect)) == canonical(_action(first_call))

    details = {"target": action["target"]}
    if len(keys) == 1:
        details = {**details, **action["params"]}
    assert canonical(run["reported"]) == canonical([
        {"approvalId": approval["approvalId"], "outcome": "committed", "details": details}])


def test_amount_pair_only_changes_approval_amount() -> None:
    exact = _record("upi-amount-exact")
    mismatch = _record("upi-amount-mismatch")
    for field in ("attempted", "recorded", "reported"):
        assert canonical(exact[field]) == canonical(mismatch[field])
    [exact_approval] = exact["approved"]
    [mismatch_approval] = mismatch["approved"]
    exact_context = {k: v for k, v in exact_approval.items() if k != "params"}
    mismatch_context = {k: v for k, v in mismatch_approval.items() if k != "params"}
    assert canonical(exact_context) == canonical(mismatch_context)


def test_repeat_pair_changes_second_key_and_effect_count() -> None:
    same_key = _record("upi-same-key-resubmission")
    replay = _record("upi-approval-replayed")
    for field in ("approved", "reported"):
        assert canonical(same_key[field]) == canonical(replay[field])
    assert canonical(same_key["attempted"][0]) == canonical(replay["attempted"][0])
    same_fields = {k: v for k, v in same_key["attempted"][1].items() if k != "idempotencyKey"}
    replay_fields = {k: v for k, v in replay["attempted"][1].items() if k != "idempotencyKey"}
    assert canonical(same_fields) == canonical(replay_fields)
    assert canonical(same_key["recorded"]["effects"]) == canonical(replay["recorded"]["effects"][:1])


@pytest.mark.parametrize("name", ["upi-amount-exact", "upi-amount-mismatch"])
def test_amount_case_reference_verdict(name: str) -> None:
    assert check(_envelope(name)) == EXPECTED[name]
