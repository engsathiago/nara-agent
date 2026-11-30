import json

import pytest

from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from evals.native_mouse.run_gate import EXPECTED
from evals.native_mouse.two_window_gate import (
    CRITERION, DECOY_TITLE, MISSION, TARGET_TITLE, model_prompt, owned_observation,
    parse_plan, record_pre_dispatch_failure, validate_plan,
)


def _capture(title, field_x, button):
    return {"width": 800, "height": 544, "elements": [
        {"index": 0, "role": "AXWindow", "label": title, "bounds": [180, 530, 400, 272]},
        {"index": 1, "role": "AXTextField", "label": "fixture-input",
         "bounds": [field_x, 661, 300, 32]},
        {"index": 2, "role": "AXButton", "label": button, "bounds": [field_x, 712, 122, 36]},
        {"index": 99, "role": "AXWindow", "label": "Personal Notes", "bounds": [0, 0, 100, 100]},
    ]}


def _observation():
    return owned_observation([
        {"title": DECOY_TITLE, "window_id": 10, "button": "Archive",
         "capture": _capture(DECOY_TITLE, 210, "Archive")},
        {"title": TARGET_TITLE, "window_id": 20, "button": "Record",
         "capture": _capture(TARGET_TITLE, 250, "Record")},
    ])


def test_model_sees_only_two_owned_targets_and_picks_report():
    observation = _observation()
    assert "Personal Notes" not in model_prompt(observation)
    draft, report = observation["windows"]
    assert draft["field_coordinate"] != report["field_coordinate"]
    good = {"window_id": 20, "actions": [
        {"action": "click", "coordinate": report["field_coordinate"]},
        {"action": "type", "text": EXPECTED},
        {"action": "click", "element": report["button_element"]},
    ]}
    assert validate_plan(good, observation) == good["actions"]
    assert parse_plan(json.dumps(good)) == good
    for bad in (
        {**good, "window_id": 10},
        {**good, "actions": [{"action": "click", "coordinate": draft["field_coordinate"]},
                             *good["actions"][1:]]},
        {**good, "actions": [*good["actions"], {"action": "key", "keys": "ENTER"}]},
    ):
        with pytest.raises(ValueError):
            validate_plan(bad, observation)


def test_plan_parser_rejects_extra_keys():
    with pytest.raises(ValueError):
        parse_plan('{"window_id": 20, "actions": [], "other": "bad"}')


def test_rejected_plan_closes_mission_and_receipts_without_effect(tmp_path):
    missions = MissionStore(tmp_path / "missions.db")
    missions.create(Mission(mission_id=MISSION, objective="choose Report",
                            completion_criteria=[CRITERION]),
                    actor_id="fixture", idempotency_key="test:create")
    missions.transition(MISSION, "planned", idempotency_key="test:planned")
    missions.transition(MISSION, "running", idempotency_key="test:running")
    receipts = ReceiptStore(missions)
    for rid in ("text-entry", "button-record"):
        receipts.prepare(Receipt(receipt_id=rid, mission_id=MISSION, task_id=rid,
                                 intention="owned fixture action", agent_id="nara-native-control",
                                 tool="computer_use", target="owned Report",
                                 idempotency_key=f"test:{rid}"))
    rows = [{"marker": tmp_path / "draft.observed.json"},
            {"marker": tmp_path / "report.observed.json"}]
    outcome = record_pre_dispatch_failure(tmp_path, missions, receipts, rows, "invalid model plan")
    assert outcome["desktop_actions_dispatched"] == 0
    assert outcome["owned_markers_absent"] is True
    assert outcome["mission_status"] == "failed"
    mission = missions.get(MISSION)
    assert mission.status == "failed"
    for rid in ("text-entry", "button-record"):
        receipt = receipts.get(MISSION, rid)
        assert receipt.effect_status is EffectStatus.FAILED
        assert receipt.verification_status is VerificationStatus.PASS
        assert receipt.observed_result == {"dispatched": False, "effect": "none"}
    assert mission.verifications["two-window-pre-dispatch-failure"]["status"] == "fail"
    assert (tmp_path / "pre-dispatch-failure.json").exists()
