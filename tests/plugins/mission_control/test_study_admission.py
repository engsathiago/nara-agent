"""Approved study must test the native skill in isolation before automatic publication."""

import json
from pathlib import Path

import pytest

from plugins.mission_control.evolution import EvolutionLab
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import Mission, Verification, VerificationStatus
from plugins.mission_control.effect_hooks import post_tool_call, pre_tool_call
from plugins.mission_control.learning_cli import open_learning_lab
from plugins.mission_control.native_skill_outcome import freeze_oracle, verify_native_skill_outcome
from plugins.mission_control.store import MissionStore
from plugins.mission_control.study_jobs import CRITERION, StudyJobs
from plugins.mission_control.verification import VerificationService
from tests.plugins.mission_control import test_study_jobs as job_tests
from tests.plugins.mission_control.test_study_jobs import command
from tests.waiting import wait_until
from tools.skills_tool import skill_view
from tools.skills_tool import find_all_skills

job_profile = job_tests.job_profile


@pytest.fixture
def admission_job(job_profile, tmp_path):
    _, _, _, _, spec, path, _, _, _ = job_profile
    evaluator = tmp_path / "canary.py"
    evaluator.write_text(
        "import hashlib, json, os, sys\nfrom pathlib import Path\n"
        f"sys.path.insert(0, {str(Path(__file__).resolve().parents[3])!r})\n"
        "from tools.skills_tool import find_all_skills\n"
        "r=json.load(sys.stdin)\nassert r['candidate'] is None\n"
        "name=r['canary']['skill_name']\n"
        "found=name in {s['name'] for s in find_all_skills()}\n"
        "path=Path(os.environ['NARA_HOME'])/'skills'/name/'SKILL.md'\n"
        "raw=path.read_bytes() if found else b''\n"
        "observed=hashlib.sha256(raw).hexdigest() if found else None\n"
        "score=float(found and r['case']['requires'] in raw.decode())\n"
        "Path('observation.json').write_text(json.dumps({'discovered':found,'skill':observed,'score':score}))\n"
        "print(json.dumps({'score':score,'artifact_paths':['observation.json'],'cost_usd':0,"
        "'observed_skill_sha256':observed}))\n", encoding="utf-8")
    cases = tmp_path / "canary-cases.json"
    cases.write_text(json.dumps({"cases": [{"case_id": "canary-new", "requires": "inspect the pinned commit",
                                           "private": "CANARY_PRIVATE_EXPECTATION"}]}), encoding="utf-8")
    spec["skill_admission"] = {"cases_file": str(cases), "evaluator": str(evaluator), "minimum_score": 1.0}
    path.write_text(json.dumps(spec), encoding="utf-8")
    return job_profile


def enqueue(profile, capsys):
    _, parser, _, plan, _, path, ctx, _, _ = profile
    code, job = command(ctx, parser, capsys, "study-enqueue", plan.gap_id, "--protocol-file", str(path))
    assert code == 0, job
    return job


def test_study_activates_exact_native_skill_after_reserved_canary(admission_job, capsys):
    home, parser, _, _, _, _, ctx, calls, web_calls = admission_job
    job = enqueue(admission_job, capsys)
    code, result = command(ctx, parser, capsys, "study-work")
    assert code == 0 and result["status"] == "completed", result
    active = list((home / "skills").glob("nara-learned-*/SKILL.md"))
    assert len(active) == 1
    assert active[0].parent.name in {skill["name"] for skill in find_all_skills()}
    assert "CANARY_PRIVATE_EXPECTATION" not in json.dumps(calls + web_calls)
    mission = MissionStore.open_default().get(job["mission_id"])
    admission = mission.diagnostics["skill_admission"]
    assert admission["status"] == "active" and len(admission["observations"]) == 2
    evolution = EvolutionLab.open_default()
    assert evolution.active_variant(admission["experiment_id"]) == admission["variant_id"]
    assert evolution.reload_variant(admission["variant_id"]) == active[0].read_bytes()
    assert open_learning_lab().verified_evaluation(admission["candidate_id"])["passed"]


def test_background_study_withdraws_admitted_skill_when_terminal_proof_conflicts(admission_job, capsys):
    home, _, registry, plan, _, _, ctx, _, _ = admission_job
    job = enqueue(admission_job, capsys)
    missions = MissionStore.open_default()
    artifacts = ArtifactStore.open_default()
    conflicting = artifacts.put_bytes(job["mission_id"], b"older contradictory evidence", producer_id="independent-verifier")
    VerificationService(missions, artifacts).record(Verification(
        verification_id="study-proof", mission_id=job["mission_id"], criterion=CRITERION,
        verifier_id="independent-verifier", executor_id="study-worker", status=VerificationStatus.PASS,
        evidence_artifact_ids=[conflicting.artifact_id], method="observed-file",
        explanation="Frozen evidence predates this study run"))

    ctx.get_config = lambda key, default=None: {"enabled": True, "interval_seconds": 600}
    hook = ctx.hooks["on_gateway_housekeeping"]
    assert hook()["study"]["state"] == "started"
    wait_until(lambda: missions.get(job["mission_id"]).status == "failed", timeout=30,
               what="background admission and automatic rollback")
    wait_until(lambda: hook()["study"]["state"] == "not_due", timeout=30,
               what="background study worker exit")
    mission = missions.get(job["mission_id"])
    state = mission.diagnostics["skill_admission"]
    assert "existing study job proof" in mission.diagnostics["study_state"]["result"]["reason"]
    admission_states = [event.payload["status"] for event in missions.events(job["mission_id"])
                        if event.event_type == "mission.diagnostic_recorded"
                        and event.payload["diagnostic_id"] == "skill_admission"]
    assert admission_states.index("active") < admission_states.index("rolled_back")
    assert mission.status == "failed" and missions.verify_projection(job["mission_id"])
    assert state["status"] == "rolled_back" and len(state["observations"]) == 2
    assert state["evaluation"]["passed"] and state["rollback"]["restored"] == state["experiment_id"] + ":baseline"
    assert EvolutionLab.open_default().active_variant(state["experiment_id"]) == state["experiment_id"] + ":baseline"
    assert open_learning_lab().memory.get("procedure:" + state["candidate_id"])["status"] == "rejected"
    assert not list((home / "skills").glob("nara-learned-*/SKILL.md"))
    assert registry.gap(plan.gap_id)["state"] == "unresolved"


def _failed_mission_after_loading_skill(missions, artifacts, mission_id, admission, *, bind_variant=True):
    oracle_id = mission_id + ":oracle"
    missions.create(Mission(mission_id=oracle_id, objective="Expected output",
                            completion_criteria=["Expected bytes are intact"]))
    missions.transition(oracle_id, "planned", actor_id="operator")
    missions.transition(oracle_id, "running", actor_id="operator")
    expected = artifacts.put_bytes(oracle_id, b"approved result", producer_id="oracle-author")
    VerificationService(missions, artifacts).verify_artifact(
        oracle_id, "Expected bytes are intact", expected.artifact_id,
        verifier_id="oracle-verifier", executor_id="oracle-author")
    missions.transition(oracle_id, "verifying", actor_id="oracle-verifier")
    missions.transition(oracle_id, "completed", actor_id="oracle-verifier")
    mission = missions.create(Mission(mission_id=mission_id, objective="Use the admitted skill",
                                     completion_criteria=["Check the delivered result"],
                                     constraints={"native_skill_oracle": freeze_oracle(
                                         missions, artifacts, oracle_id, expected.artifact_id)}))
    missions.transition(mission.mission_id, "planned", actor_id="operator")
    missions.transition(mission.mission_id, "running", actor_id="worker")
    task_id = mission_id + ":task"
    missions.request_task(mission_id, task_id, {"title": "Produce the result"})
    missions.link_task(mission_id, task_id, task_id, "active")
    call_id = mission_id + ":skill-view"
    args = {"name": admission["skill_name"]}
    pre_tool_call(tool_name="skill_view", args=args, task_id=task_id, session_id=mission_id,
                  turn_id="turn-1", tool_call_id=call_id)
    result = skill_view(admission["skill_name"])
    assert json.loads(result)["success"] is True
    post_tool_call(tool_name="skill_view", args=args, result=result, status="ok", task_id=task_id,
                   session_id=mission_id, turn_id="turn-1", tool_call_id=call_id)
    repeated_call = call_id + ":again"
    pre_tool_call(tool_name="skill_view", args=args, task_id=task_id, session_id=mission_id,
                  turn_id="turn-2", tool_call_id=repeated_call)
    post_tool_call(tool_name="skill_view", args=args, result=skill_view(admission["skill_name"]), status="ok",
                   task_id=task_id, session_id=mission_id, turn_id="turn-2", tool_call_id=repeated_call)
    observed = artifacts.put_bytes(
        mission_id, b"independent failed result: " + mission_id.encode(), producer_id="worker")
    if bind_variant:
        proof = verify_native_skill_outcome(
            missions, artifacts, mission_id, "Check the delivered result", observed.artifact_id,
            verifier_id="oracle", executor_id="worker")
        return artifacts.get(mission_id, proof.evidence_artifact_ids[0])
    evidence = artifacts.put_bytes(
        mission_id, b"forged failure", producer_id="oracle", metadata={})
    VerificationService(missions, artifacts).record(Verification(
        verification_id=mission_id + ":forged", mission_id=mission_id,
        criterion="Check the delivered result", verifier_id="oracle", executor_id="worker",
        status=VerificationStatus.FAIL, evidence_artifact_ids=[evidence.artifact_id],
        method="native-skill-outcome", explanation="unbound claim"))
    missions.transition(mission_id, "failed", actor_id="oracle", reason="untrusted failure")
    return evidence


def test_background_rolls_back_active_skill_after_two_verified_runtime_failures(admission_job, capsys):
    home, parser, registry, _, _, _, ctx, _, _ = admission_job
    job = enqueue(admission_job, capsys)
    _, completed = command(ctx, parser, capsys, "study-work")
    assert completed["status"] == "completed"
    missions = MissionStore.open_default()
    artifacts = ArtifactStore.open_default()
    admission = missions.get(job["mission_id"]).diagnostics["skill_admission"]
    assert admission["status"] == "active"

    _failed_mission_after_loading_skill(missions, artifacts, "regression-one", admission)
    assert StudyJobs(missions, registry, None, None).monitor_regressions()["status"] == "no_regression"
    assert missions.get(job["mission_id"]).diagnostics["skill_admission"]["status"] == "active"
    _failed_mission_after_loading_skill(missions, artifacts, "regression-two", admission)

    ctx.get_config = lambda key, default=None: {"enabled": True, "interval_seconds": 600}
    hook = ctx.hooks["on_gateway_housekeeping"]
    assert hook()["study"]["state"] == "started"
    wait_until(lambda: missions.get(job["mission_id"]).diagnostics["skill_admission"]["status"] == "rolled_back",
               timeout=30, what="verified regression rollback")
    wait_until(lambda: hook()["study"]["state"] == "not_due", timeout=30,
               what="background regression worker exit")
    current = missions.get(job["mission_id"])
    diagnosis = current.diagnostics["regression_monitor"]
    assert diagnosis["status"] == "rolled_back"
    assert {row["mission_id"] for row in diagnosis["failures"]} == {"regression-one", "regression-two"}
    assert all(row["evidence_artifact_ids"] for row in diagnosis["failures"])
    assert EvolutionLab.open_default().active_variant(admission["experiment_id"]) == admission["experiment_id"] + ":baseline"
    assert open_learning_lab().memory.get("procedure:" + admission["candidate_id"])["status"] == "rejected"
    assert not list((home / "skills").glob("nara-learned-*/SKILL.md"))
    _, listed = command(ctx, parser, capsys, "study-jobs")
    assert next(row for row in listed if row["job_id"] == job["mission_id"])["regression_monitor"]["status"] == "rolled_back"
    assert StudyJobs(missions, registry, None, None).monitor_regressions()["status"] == "no_regression"


@pytest.mark.parametrize("corruption", ["tampered", "unbound"])
def test_regression_monitor_rejects_untrusted_failure_evidence(admission_job, capsys, corruption):
    _, parser, registry, _, _, _, ctx, _, _ = admission_job
    job = enqueue(admission_job, capsys)
    _, completed = command(ctx, parser, capsys, "study-work")
    assert completed["status"] == "completed"
    missions = MissionStore.open_default()
    artifacts = ArtifactStore.open_default()
    admission = missions.get(job["mission_id"]).diagnostics["skill_admission"]
    first = _failed_mission_after_loading_skill(
        missions, artifacts, "tampered-one", admission, bind_variant=corruption != "unbound")
    _failed_mission_after_loading_skill(missions, artifacts, "tampered-two", admission)
    if corruption == "tampered":
        Path(first.location).write_bytes(b"altered evidence")

    assert StudyJobs(missions, registry, None, None).monitor_regressions()["status"] == "no_regression"
    assert missions.get(job["mission_id"]).diagnostics["skill_admission"]["status"] == "active"


def test_runtime_oracle_verifier_produces_real_regression_evidence(admission_job, capsys):
    """A registered verifier tool compares frozen bytes before the monitor may withdraw a skill."""
    _, parser, registry, _, _, _, ctx, _, _ = admission_job
    job = enqueue(admission_job, capsys)
    assert command(ctx, parser, capsys, "study-work")[1]["status"] == "completed"
    missions = MissionStore.open_default()
    artifacts = ArtifactStore.open_default()
    admission = missions.get(job["mission_id"]).diagnostics["skill_admission"]

    oracle_id = "native-skill-oracle"
    missions.create(Mission(mission_id=oracle_id, objective="Frozen expected output",
                            completion_criteria=["Expected bytes are intact"]))
    missions.transition(oracle_id, "planned", actor_id="operator")
    missions.transition(oracle_id, "running", actor_id="operator")
    expected = artifacts.put_bytes(oracle_id, b"approved result\n", producer_id="oracle-author")
    VerificationService(missions, artifacts).verify_artifact(
        oracle_id, "Expected bytes are intact", expected.artifact_id,
        verifier_id="oracle-verifier", executor_id="oracle-author")
    missions.transition(oracle_id, "verifying", actor_id="oracle-verifier")
    missions.transition(oracle_id, "completed", actor_id="oracle-verifier")

    def run_case(mission_id, observed_bytes, *, load_skill=True):
        code, created = command(
            ctx, parser, capsys, "create", "Use the admitted skill",
            "--criterion", "Check the delivered result", "--mission-id", mission_id,
            "--native-skill-oracle-mission", oracle_id,
            "--native-skill-oracle-artifact", expected.artifact_id)
        assert code == 0, created
        missions.transition(mission_id, "planned", actor_id="operator")
        missions.transition(mission_id, "running", actor_id="worker")
        task_id = mission_id + ":task"
        missions.request_task(mission_id, task_id, {"title": "Produce the result"})
        missions.link_task(mission_id, task_id, task_id, "active")
        if load_skill:
            args = {"name": admission["skill_name"]}
            call_id = mission_id + ":skill-view"
            pre_tool_call(tool_name="skill_view", args=args, task_id=task_id,
                          session_id=mission_id, turn_id="turn-1", tool_call_id=call_id)
            post_tool_call(tool_name="skill_view", args=args,
                           result=skill_view(admission["skill_name"]), status="ok", task_id=task_id,
                           session_id=mission_id, turn_id="turn-1", tool_call_id=call_id)
        output = artifacts.put_bytes(mission_id, observed_bytes, producer_id="worker")
        result = json.loads(ctx.tools["nara_native_skill_verify"]["handler"](
            {"mission_id": mission_id, "criterion": "Check the delivered result",
             "observed_artifact_id": output.artifact_id}, session_id="independent-verifier"))
        code = 1 if result["status"] == "refused" else 0
        return code, result, output.artifact_id

    code, passed, passed_artifact = run_case("native-skill-pass", b"approved result\n")
    assert code == 0 and passed["status"] == "pass"
    assert missions.get("native-skill-pass").status == "running"
    recorded = missions.get("native-skill-pass").verifications[passed["verification_id"]]
    assert (recorded["verifier_id"], recorded["executor_id"]) == ("independent-verifier", "worker")
    unbound = json.loads(ctx.tools["nara_native_skill_verify"]["handler"](
        {"mission_id": "native-skill-pass", "criterion": "Check the delivered result",
         "observed_artifact_id": passed_artifact}))
    assert unbound["status"] == "refused"
    self_check = json.loads(ctx.tools["nara_native_skill_verify"]["handler"](
        {"mission_id": "native-skill-pass", "criterion": "Check the delivered result",
         "observed_artifact_id": passed_artifact}, session_id="worker"))
    assert self_check["status"] == "refused"
    code, refused, _ = run_case("native-skill-no-load", b"wrong result\n", load_skill=False)
    assert code == 1 and "skill" in refused["reason"].lower()
    assert not missions.get("native-skill-no-load").verifications

    for mission_id in ("native-skill-fail-one", "native-skill-fail-two"):
        code, failed, observed_id = run_case(mission_id, b"wrong result\n" + mission_id.encode())
        assert code == 0 and failed["status"] == "fail"
        current = missions.get(mission_id)
        assert current.status == "failed"
        evidence = artifacts.get(mission_id, failed["evidence_artifact_ids"][0])
        assert evidence.metadata["variant_id"] == admission["variant_id"]
        assert evidence.metadata["skill_sha256"] == admission["skill_sha256"]
        assert missions.verify_projection(mission_id)
        before_replay = len(missions.events(mission_id))
        replayed = json.loads(ctx.tools["nara_native_skill_verify"]["handler"](
            {"mission_id": mission_id, "criterion": "Check the delivered result",
             "observed_artifact_id": observed_id}, session_id="independent-verifier"))
        code = 0 if replayed["status"] == "fail" else 1
        assert code == 0 and replayed["verification_id"] == failed["verification_id"]
        assert len(missions.events(mission_id)) == before_replay
    assert StudyJobs(missions, registry, None, None).monitor_regressions()["status"] == "rolled_back"


def test_housekeeping_verifies_real_tool_results_and_rolls_back(admission_job, capsys):
    _, parser, _, _, _, _, ctx, _, _ = admission_job
    job = enqueue(admission_job, capsys)
    assert command(ctx, parser, capsys, "study-work")[1]["status"] == "completed"
    missions = MissionStore.open_default()
    artifacts = ArtifactStore.open_default()
    admission = missions.get(job["mission_id"]).diagnostics["skill_admission"]
    oracle_id = "auto-verifier-oracle"
    missions.create(Mission(mission_id=oracle_id, objective="Expected tool result",
                            completion_criteria=["Expected bytes are intact"]))
    missions.transition(oracle_id, "planned")
    missions.transition(oracle_id, "running")
    expected = artifacts.put_bytes(oracle_id, b"approved result\n", producer_id="oracle-author")
    VerificationService(missions, artifacts).verify_artifact(
        oracle_id, "Expected bytes are intact", expected.artifact_id,
        verifier_id="oracle-verifier", executor_id="oracle-author")
    missions.transition(oracle_id, "verifying")
    missions.transition(oracle_id, "completed")

    def run_case(mission_id, output, *, load_skill=True, oracle=True, executor_session=None):
        args = ["create", "Check a tool result", "--criterion", "Exact tool result",
                "--mission-id", mission_id]
        if oracle:
            args += ["--native-skill-oracle-mission", oracle_id,
                     "--native-skill-oracle-artifact", expected.artifact_id,
                     "--native-skill-result-tool", "result_tool"]
        assert command(ctx, parser, capsys, *args)[0] == 0
        missions.transition(mission_id, "planned")
        missions.transition(mission_id, "running")
        task_id = mission_id + ":task"
        missions.request_task(mission_id, task_id, {"title": "Produce output"})
        missions.link_task(mission_id, task_id, task_id, "active")
        session = executor_session or mission_id + ":worker"
        if load_skill:
            skill_args = {"name": admission["skill_name"]}
            call_id = mission_id + ":skill-view"
            pre_tool_call(tool_name="skill_view", args=skill_args, task_id=task_id,
                          session_id=session, turn_id="turn-1", tool_call_id=call_id)
            post_tool_call(tool_name="skill_view", args=skill_args,
                           result=skill_view(admission["skill_name"]), status="ok", task_id=task_id,
                           session_id=session, turn_id="turn-1", tool_call_id=call_id)
        call_id = mission_id + ":result"
        pre_tool_call(tool_name="result_tool", args={}, task_id=task_id,
                      session_id=session, turn_id="turn-1", tool_call_id=call_id)
        post_tool_call(tool_name="result_tool", args={}, result=output, status="ok", task_id=task_id,
                       session_id=session, turn_id="turn-1", tool_call_id=call_id)
        return ctx.hooks["on_gateway_housekeeping"](), session

    passed, passed_worker = run_case("auto-pass", "approved result\n")
    assert passed["native_skill_verification"]["verified"][0]["status"] == "pass"
    verification = next(iter(missions.get("auto-pass").verifications.values()))
    assert verification["executor_id"] == passed_worker
    assert verification["verifier_id"] == "native-skill-verifier-service"
    events = len(missions.events("auto-pass"))
    assert ctx.hooks["on_gateway_housekeeping"]()["native_skill_verification"]["verified"] == []
    assert len(missions.events("auto-pass")) == events

    missing_skill, _ = run_case("auto-no-skill", "wrong result", load_skill=False)
    assert missing_skill["native_skill_verification"]["verified"] == []
    assert not missions.get("auto-no-skill").verifications
    no_oracle, _ = run_case("auto-no-oracle", "wrong result", oracle=False)
    assert no_oracle["native_skill_verification"]["verified"] == []
    assert not missions.get("auto-no-oracle").verifications
    self_check, _ = run_case("auto-self-check", "wrong result",
                             executor_session="native-skill-verifier-service")
    assert self_check["native_skill_verification"]["verified"] == []
    assert not missions.get("auto-self-check").verifications

    first, _ = run_case("auto-fail-one", "wrong first result")
    assert first["native_skill_verification"]["verified"][0]["status"] == "fail"
    assert first["native_skill_regression"]["status"] == "no_regression"
    second, _ = run_case("auto-fail-two", "wrong second result")
    assert second["native_skill_verification"]["verified"][0]["status"] == "fail"
    assert second["native_skill_regression"]["status"] == "rolled_back"
    assert missions.get("auto-fail-one").status == "failed"
    assert missions.get("auto-fail-two").status == "failed"
    assert missions.get(job["mission_id"]).diagnostics["skill_admission"]["status"] == "rolled_back"


def test_evaluation_only_canary_proves_transfer_without_publishing(admission_job, capsys):
    home, parser, _, _, spec, path, ctx, _, _ = admission_job
    spec["skill_admission"]["evaluation_only"] = True
    path.write_text(json.dumps(spec), encoding="utf-8")
    job = enqueue(admission_job, capsys)
    assert len(job["completion_criteria"]) == 1
    code, result = command(ctx, parser, capsys, "study-work")
    assert code == 0 and result["status"] == "completed", result
    mission = MissionStore.open_default().get(job["mission_id"])
    admission = mission.diagnostics["skill_admission"]
    assert admission["status"] == "evaluated"
    assert admission["evaluation"]["passed"] is True
    assert len(admission["observations"]) == 2
    assert not list((home / "skills").glob("nara-learned-*/SKILL.md"))
    assert EvolutionLab.open_default().active_variant(admission["experiment_id"]) == admission["experiment_id"] + ":baseline"
    assert open_learning_lab().load(admission["candidate_id"]).status == "candidate"
    assert "skill-proof" not in mission.verifications


def test_failed_canary_never_publishes_native_skill(admission_job, capsys):
    home, parser, registry, plan, spec, _, ctx, _, _ = admission_job
    canary = Path(spec["skill_admission"]["cases_file"])
    canary.write_text(json.dumps({"cases": [{"case_id": "canary-new", "requires": "missing procedure"}]}), encoding="utf-8")
    enqueue(admission_job, capsys)
    _, result = command(ctx, parser, capsys, "study-work")
    assert result["status"] == "admission_failed", result
    assert not list((home / "skills").glob("nara-learned-*/SKILL.md"))
    assert registry.gap(plan.gap_id)["state"] == "unresolved"


def test_admission_cases_are_disjoint_and_frozen_before_research(admission_job, capsys):
    _, parser, _, plan, spec, path, ctx, calls, web_calls = admission_job
    canary = Path(spec["skill_admission"]["cases_file"])
    canary.write_text(json.dumps({"cases": [{"case_id": "holdout", "requires": "same case"}]}), encoding="utf-8")
    code, failure = command(ctx, parser, capsys, "study-enqueue", plan.gap_id, "--protocol-file", str(path))
    assert code == 1 and "disjoint" in failure["message"]
    assert calls == [] and web_calls == []


def test_admitted_skill_can_be_rolled_back_even_if_case_files_change(admission_job, capsys):
    home, parser, _, _, _, _, ctx, _, _ = admission_job
    job = enqueue(admission_job, capsys)
    _, result = command(ctx, parser, capsys, "study-work")
    assert result["status"] == "completed", result
    missions = MissionStore.open_default()
    state = missions.get(job["mission_id"]).diagnostics["skill_admission"]
    protocol = json.loads(Path(job["constraints"]["protocol"]["path"]).read_text(encoding="utf-8-sig"))
    Path(protocol["skill_admission"]["files"]["cases_file"]["path"]).write_bytes(b"changed")
    for _ in range(2):
        code, rolled = command(ctx, parser, capsys, "study-rollback", job["mission_id"], "--reason", "operator rollback")
        assert code == 0 and rolled["status"] == "rolled_back", rolled
    assert not list((home / "skills").glob("nara-learned-*/SKILL.md"))
    assert EvolutionLab.open_default().active_variant(state["experiment_id"]) == state["experiment_id"] + ":baseline"
    assert open_learning_lab().memory.get("procedure:" + state["candidate_id"])["status"] == "rejected"


@pytest.mark.parametrize("boundary", ["pending", "observed", "approved", "active"])
def test_admission_restart_never_repeats_confirmed_calls(admission_job, capsys, monkeypatch, boundary):
    from plugins.mission_control.study_admission import StudyAdmission

    _, parser, _, _, _, _, ctx, calls, web_calls = admission_job
    job = enqueue(admission_job, capsys)
    save = StudyAdmission._save

    class Interrupted(BaseException):
        pass

    def stop(self):
        save(self)
        state = self.state
        match = {"pending": bool(state["pending_call"]), "observed": len(state["observations"]) == 1,
                 "approved": state["status"] == "approved", "active": state["status"] == "active"}[boundary]
        if match:
            raise Interrupted()

    with monkeypatch.context() as patch:
        patch.setattr(StudyAdmission, "_save", stop)
        with pytest.raises(Interrupted):
            command(ctx, parser, capsys, "study-work")
    capsys.readouterr()
    _, resumed = command(ctx, parser, capsys, "study-work")
    assert resumed["status"] == ("admission_failed" if boundary == "pending" else "completed"), resumed
    state = MissionStore.open_default().get(job["mission_id"]).diagnostics["skill_admission"]
    assert len(state["observations"]) == (0 if boundary == "pending" else 2)
    assert len(calls) == 1 and len(web_calls) == 2


def test_publication_retries_without_new_canaries_or_duplicate_memory(admission_job, capsys, monkeypatch):
    from plugins.mission_control.learning import LearningLab

    _, parser, _, _, _, _, ctx, calls, web_calls = admission_job
    job = enqueue(admission_job, capsys)
    promote = LearningLab.promote

    def interrupted(self, *args, **kwargs):
        promote(self, *args, **kwargs)
        raise OSError("transient publication interruption")

    with monkeypatch.context() as patch:
        patch.setattr(LearningLab, "promote", interrupted)
        _, pending = command(ctx, parser, capsys, "study-work")
    assert pending["status"] == "publication_pending", pending
    code, listed = command(ctx, parser, capsys, "study-jobs")
    observed = next(row for row in listed if row["job_id"] == job["mission_id"])
    assert code == 0 and observed["admission"]["status"] == "publishing"
    assert observed["admission"]["reason"] == "transient publication interruption"
    store = MissionStore.open_default()
    before = store.get(job["mission_id"]).diagnostics["skill_admission"]
    lab = open_learning_lab()
    memory = lab.memory.get("procedure:" + before["candidate_id"])
    _, finished = command(ctx, parser, capsys, "study-work")
    assert finished["status"] == "completed", finished
    after = store.get(job["mission_id"]).diagnostics["skill_admission"]
    assert after["observations"] == before["observations"] and len(calls) == 1 and len(web_calls) == 2
    assert lab.memory.get("procedure:" + before["candidate_id"])["version"] == memory["version"]


def test_gateway_worker_automatically_admits_the_verified_skill(admission_job):
    from tests.waiting import wait_until

    home, _, _, _, spec, _, ctx, _, _ = admission_job
    ctx.get_config = lambda key, default=None: {"enabled": True, "protocols": {"repositories": spec}, "interval_seconds": 600}
    hook = ctx.hooks["on_gateway_housekeeping"]
    assert hook()["study"]["state"] == "started"
    try:
        wait_until(lambda: any(job.status == "completed" and job.constraints.get("study_job")
                               for job in MissionStore.open_default().list()),
                   timeout=30, what="background native skill admission")
        assert list((home / "skills").glob("nara-learned-*/SKILL.md"))
    finally:
        wait_until(lambda: hook()["study"]["state"] == "not_due", timeout=30, what="background admission worker exit")


def test_canary_with_wrong_skill_identity_cannot_activate(admission_job, capsys):
    home, parser, _, _, spec, _, ctx, _, _ = admission_job
    path = Path(spec["skill_admission"]["evaluator"])
    path.write_text(path.read_text(encoding="utf-8-sig").replace("'observed_skill_sha256':observed", "'observed_skill_sha256':'wrong-hash'"), encoding="utf-8")
    enqueue(admission_job, capsys)
    _, result = command(ctx, parser, capsys, "study-work")
    assert result["status"] == "failed" and "exact declared native skill" in result["reason"], result
    assert not list((home / "skills").glob("nara-learned-*/SKILL.md"))


def test_corrupt_canary_after_partial_publication_withdraws_the_skill(admission_job, capsys, monkeypatch):
    from plugins.mission_control.learning import LearningLab

    home, parser, _, _, _, _, ctx, _, _ = admission_job
    job = enqueue(admission_job, capsys)
    promote = LearningLab.promote

    def interrupted(self, *args, **kwargs):
        promote(self, *args, **kwargs)
        raise OSError("publication not committed")

    with monkeypatch.context() as patch:
        patch.setattr(LearningLab, "promote", interrupted)
        _, pending = command(ctx, parser, capsys, "study-work")
    assert pending["status"] == "publication_pending"
    state = MissionStore.open_default().get(job["mission_id"]).diagnostics["skill_admission"]
    Path(state["observations"][0]["result"]["evidence"][-1]["path"]).write_bytes(b"corrupted")
    _, failed = command(ctx, parser, capsys, "study-work")
    assert failed["status"] == "failed", failed
    assert not list((home / "skills").glob("nara-learned-*/SKILL.md"))
    assert open_learning_lab().memory.get("procedure:" + state["candidate_id"])["status"] == "rejected"
    assert EvolutionLab.open_default().active_variant(state["experiment_id"]) == state["experiment_id"] + ":baseline"


@pytest.mark.parametrize("stage", ["pending", "observed", "activated"])
def test_killed_admission_recovers_without_reexecuting_canaries(admission_job, capsys, tmp_path, stage):
    import os
    import subprocess
    import sys
    from tests.waiting import wait_until

    home, parser, _, _, spec, _, ctx, calls, web_calls = admission_job
    trace = tmp_path / "canary-calls.jsonl"
    evaluator = Path(spec["skill_admission"]["evaluator"])
    evaluator.write_text(evaluator.read_text(encoding="utf-8-sig").replace(
        "r=json.load(sys.stdin)\n",
        "r=json.load(sys.stdin)\n"
        f"with open({str(trace)!r},'a',encoding='utf-8') as out:\n"
        " out.write(json.dumps(r['canary']['variant'])+'\\n')\n"), encoding="utf-8")
    job = enqueue(admission_job, capsys)
    marker, logs = tmp_path / "ready", tmp_path / "worker.log"
    env = {key: value for key, value in os.environ.items()
           if key in {"PATH", "PYTHONPATH", "SYSTEMROOT", "WINDIR", "TZ", "LANG"}}
    env["NARA_HOME"] = str(home)
    with logs.open("w", encoding="utf-8") as output:
        child = subprocess.Popen([sys.executable, "-m", "tests.plugins.mission_control.study_admission_worker",
                                  stage, str(marker)], env=env, stdout=output, stderr=output)
        try:
            wait_until(lambda: marker.exists() or child.poll() is not None,
                       timeout=30, what="owned admission checkpoint")
            assert marker.exists() and child.poll() is None, logs.read_text(encoding="utf-8-sig")
            code, busy = command(ctx, parser, capsys, "study-work")
            assert code == 1 and "already executing" in busy["message"]
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=10)
    _, resumed = command(ctx, parser, capsys, "study-work")
    assert resumed["status"] == ("admission_failed" if stage == "pending" else "completed"), resumed
    observed = [json.loads(line) for line in trace.read_text(encoding="utf-8-sig").splitlines()] if trace.exists() else []
    assert observed == ([] if stage == "pending" else ["baseline", "candidate"])
    assert calls == [] and web_calls == []
    assert MissionStore.open_default().verify_projection(job["mission_id"])


def test_pending_publication_can_be_cancelled_before_a_skill_file_exists(admission_job, capsys, monkeypatch):
    from plugins.mission_control import learning_deployment

    home, parser, _, _, _, _, ctx, _, _ = admission_job
    job = enqueue(admission_job, capsys)

    def unavailable(*args):
        raise OSError("native skill directory unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(learning_deployment, "_publish", unavailable)
        _, pending = command(ctx, parser, capsys, "study-work")
    assert pending["status"] == "publication_pending", pending
    code, rolled = command(ctx, parser, capsys, "study-rollback", job["mission_id"], "--reason", "cancel publication")
    assert code == 0 and rolled["status"] == "rolled_back", rolled
    state = MissionStore.open_default().get(job["mission_id"]).diagnostics["skill_admission"]
    assert state["unpublished_cancelled"]
    assert open_learning_lab().memory.get("procedure:" + state["candidate_id"])["status"] == "rejected"
    assert not list((home / "skills").rglob("SKILL.md"))
