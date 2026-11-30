"""Assertions for declared synthetic exploration behavior, not model competence."""

import hashlib
import json


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _reserved(credit):
    return [row for row in credit.get("reservations", {}).values() if row["receipt"]["status"] == "reserved"]


def _office(office, count):
    return (len(office["tasks"]) == count and len(office["workers"]) == count
            and all(row["status"] == "released" for row in office["workers"])
            and office["status"] == "running" and not office["verification_counts"])


def _pair(report, rows):
    if len(rows) != 2:
        return False
    left, right = (row.get("execution_pair", {}) for row in rows)
    common = {key: value for key, value in left.items() if key != "role"}
    record = report["records"]["primary"]
    context = report["issued_tasks"][0]["task"]["context"]
    budget = {"worker_profile": {"version": 1, "toolsets": ["terminal"], "max_iterations": 4},
              "max_iterations": 4, "terminal": {"image": report["image"], "docker_host": report["docker_host"]}}
    return (left.get("role") == "control" and right.get("role") == "challenger"
            and common == {key: value for key, value in right.items() if key != "role"}
            and left.get("source_task_index") == 0
            and left.get("original_context_sha256") == hashlib.sha256(context.encode()).hexdigest()
            and left.get("snapshot_sha256") == _hash({record["memory_id"]: record["content"][:16000]})
            and left.get("execution_budget_sha256") == _hash(budget))


def check(report):
    from evals.automatic_exploration.run import MODELS, HOST_ONLY, PARENT_ONLY, ORACLE_ONLY
    steps, scenario = report["steps"], report["scenario"]
    rows = steps[3]["joined"].get("results", [])
    following = report["next_mission"]["joined"].get("results", [])
    paired = scenario != "incompatible"
    success = scenario == "success"
    replay = report["replay"]
    child_http = [row for row in report["http"] if row["request"].get("model") in MODELS
                  and isinstance(row["request"].get("messages"), list)]
    wire = json.dumps([row["request"] for row in child_http])
    restart = report["restarted_replay"]
    result = {
        "native_restart_restores_equal_environment": restart["original_environment"] == restart["restored_environment"],
        "native_restart_replays_without_effects": restart["new_http"] == 0 and restart["new_evaluations"] == 0
            and restart["credit_unchanged"] and restart["events_unchanged"]
            and len(restart["joined"].get("results", [])) == len(rows)
            and all(row.get("replayed") and row.get("new_api_calls") == 0 for row in restart["joined"].get("results", [])),
        "three_native_baselines_before_quota": all(
            len(step["joined"].get("results", [])) == 1
            and step["joined"]["results"][0].get("model") == MODELS[0]
            and step["joined"]["results"][0].get("status") == "completed"
            and len(step["credit"].get("baselines", {})) == index + 1
            and not _reserved(step["credit"]) for index, step in enumerate(steps[:3])),
        "identical_original_requests_without_forcing": all(
            row["task"] == report["issued_tasks"][0]["task"] for row in report["issued_tasks"][:4])
            and not any(key in report["issued_tasks"][0]["task"] for key in ("min_context", "model", "specialist_id")),
        "original_preserved": bool(rows and rows[0].get("task_index") == 0 and rows[0].get("model") == MODELS[0]
                                   and rows[0].get("status") == "completed" and rows[0].get("summary") == "0"),
        "quota_counts_native_starts_and_never_refunds": len(report["credit"].get("baselines", {})) == 4
            and len(_reserved(report["credit"])) == int(paired),
        "next_mission_uses_only_eligible_results": len(following) == 1
            and following[0].get("model") == MODELS[int(success)]
            and following[0].get("summary") == ("45" if success else "0"),
        "replay_zero_inference_grade_or_mutation": replay["new_http"] == 0 and replay["new_evaluations"] == 0
            and replay["credit_unchanged"] and replay["events_unchanged"]
            and len(replay["joined"].get("results", [])) == len(rows)
            and all(row.get("replayed") and row.get("new_api_calls") == 0
                    for row in replay["joined"].get("results", [])),
        "office_real_tasks_leases_released": _office(report["office"], 5 if scenario in ("success", "failure") else 4)
            and _office(report["next_mission"]["office"], 1),
        "independent_native_evaluation_count": len(report["evaluator_calls"]) == (6 if success else 5),
        "grader_received_private_oracle": bool(report["grades"]) and all(
            proof.get("oracle_received") for grade in report["grades"] for proof in grade["evidence"]),
        "private_context_not_forwarded": not any(marker in wire for marker in (HOST_ONLY, PARENT_ONLY, ORACLE_ONLY)),
        "actual_terminal_reads": bool(report["observations"]) and all(
            row["terminal"]["host_marker_absent"] and row["terminal"]["total"] == sum(row["terminal"]["values"])
            for row in report["observations"]),
        "only_terminal_child_surface": bool(child_http) and all(
            [tool["function"]["name"] for tool in row["request"].get("tools", [])] == ["terminal"] for row in child_http),
        "owned_containers_cleaned": report["remaining_containers"] == 0,
        "comparison_count": len(report["comparisons"]) == int(success),
    }
    if paired:
        result["pair_same_snapshot_input_budget"] = _pair(report, rows)
    else:
        result["incompatible_candidate_never_called"] = len(rows) == 1 and all(
            row["request"].get("model") != MODELS[1] for row in report["http"])
    next_decision = report["decisions"][-1]["joint_decision"]
    result["durable_next_route_reason"] = (next_decision["basis"] == "verified_joint_outcomes"
        and next_decision["chosen"]["model"] == MODELS[int(success)]
        and next_decision["chosen"]["performance"]["evidence_results"])
    if scenario == "incompatible":
        result["incompatible_excluded_before_ranking"] = all(any(
            row["model"] == MODELS[1] and row["reason"] == "scoped_route_without_terminal"
            for row in decision["joint_decision"]["excluded"]) for decision in report["decisions"])
    if success:
        comparison = report["comparisons"][0]["result"] if report["comparisons"] else {}
        result["independent_pair_scores"] = comparison.get("control_score") == 0 and comparison.get("challenger_score") == 1
        result["distinct_containers_workers_same_read"] = (len(rows) == 2 and rows[0].get("container_id")
            and rows[1].get("container_id") and rows[0]["container_id"] != rows[1]["container_id"]
            and rows[0]["worker_id"] != rows[1]["worker_id"] and rows[0]["read_evidence"] == rows[1]["read_evidence"])
        result["challenger_completed"] = len(rows) == 2 and rows[1].get("summary") == "38" and rows[1].get("status") == "completed"
    else:
        result["no_failed_or_incompatible_pair_ranking"] = all(row["model"] != MODELS[1] for row in report["performance"])
    if scenario == "probe_failure":
        result["unavailable_extra_skipped_before_inference"] = len(rows) == 2 and rows[1].get("status") == "skipped" and (
            rows[1].get("reason") == "challenger_model_unavailable" and rows[1].get("api_calls") == 0
            and not any(row["request"].get("model") == MODELS[1] for row in child_http))
    if scenario == "failure":
        result["failure_is_real_controlled_http_error"] = len(rows) == 2 and rows[1].get("status") == "error" and any(
            row["request"].get("model") == MODELS[1] and row["status"] == 400 for row in child_http)
    return {key: bool(value) for key, value in result.items()}
