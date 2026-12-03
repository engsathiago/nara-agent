"""Supply selected specialist instructions through the native pre-tool hook."""

from __future__ import annotations

import copy
import logging
import secrets
import sqlite3
from typing import Any

from nara_cli.config import load_config_readonly
from plugins.mission_control import effect_hooks
from plugins.mission_control.store import MissionStoreError
from plugins.mission_control.specialist_bindings import _BOUND_TASK_FIELDS, digest, freeze_call
from plugins.mission_control.specialists import SpecialistResolver


logger = logging.getLogger(__name__)


def _tasks(args: dict) -> list[dict]:
    if str(args.get("action") or "").strip().lower() not in ("", "spawn"):
        return []
    tasks = args.get("tasks")
    if tasks is None:
        tasks = [args]
    if not isinstance(tasks, list) or not tasks:
        return []
    for task in tasks:
        if not isinstance(task, dict) or not isinstance(task.get("goal"), str) or not task["goal"].strip():
            return []
        if task.get("context") is not None and not isinstance(task["context"], str):
            return []
    return tasks


def _enabled() -> bool:
    config = load_config_readonly() or {}
    entries = (config.get("plugins") or {}).get("entries") or {}
    settings = entries.get("mission_control") or {}
    return (settings.get("settings") or {}).get("specialist_delegation", True) is not False


def _specialist(task: dict, resolver: SpecialistResolver | None, decision=None) -> dict:
    decision = decision or (resolver.resolve(task["goal"], category=task.get("task_category")) if resolver else
                {"selected": None, "model": None, "decision_id": "specialist-delegation-disabled"})
    selected = decision["selected"]
    if selected is None:
        return {"selected": None, "decision_id": decision["decision_id"], "instructions": "",
                "model_recommendation": decision["model"]}
    loaded = resolver.load_selected(selected["source"], selected["specialist_id"])
    instructions = loaded["instructions"]
    if not isinstance(instructions, str) or not instructions.strip():
        raise ValueError("selected specialist has empty instructions")
    prompt_hash = digest(instructions)
    if prompt_hash != selected["prompt_hash"] or prompt_hash != loaded["prompt_hash"]:
        raise ValueError("selected specialist prompt hash changed during preparation")
    label = f"{selected['source']}:{selected['specialist_id']}"
    origin = f"Skill file: {loaded['path']}\n" if selected["source"] == "skill" else ""
    section = (f"[Nara specialist {label}; sha256={prompt_hash}; decision={decision['decision_id']}]\n"
               f"{origin}{instructions}\n[End Nara specialist instructions]")
    task["context"] = "\n\n".join(part for part in (task.get("context"), section) if part)
    return {"selected": selected, "decision_id": decision["decision_id"],
            "instructions": instructions, "model_recommendation": decision["model"]}


def _bind_task(task, resolver, profiles, config, session_id, dispatch_settings, execution_environment, execution_capabilities, model_inventory=None):
    from plugins.mission_control.outcome_contracts import freeze_evaluation
    from plugins.mission_control.joint_selection import choose_joint
    scoped = task.get('execution') in ('scoped_terminal', 'scoped_workspace')
    base = {'execution_environment': copy.deepcopy(execution_environment),
            'dispatch_settings': {**dispatch_settings, **{key: task[key] for key in ('role', 'output_schema') if key in task}}}
    if model_inventory is not None:
        base['model_inventory'] = copy.deepcopy(model_inventory)
    if task.get('execution') == 'scoped_workspace':
        from plugins.mission_control.workspace_routing import freeze_workspace_spec
        base['workspace_spec'] = freeze_workspace_spec(task, config, session_id)
    evaluation = freeze_evaluation(task, config, session_id)
    if evaluation:
        base['evaluation'] = evaluation
    decision = (resolver.resolve(task['goal'], category=task.get('task_category')) if resolver else
                {'selected': None, 'model': None, 'decision_id': 'specialist-delegation-disabled'})
    joint = choose_joint(task, resolver, decision, profiles, config, base, execution_capabilities)
    if joint:
        decision, fields = joint
        base.update(fields, execution_capabilities=copy.deepcopy(execution_capabilities))
    bound = {**_specialist(task, resolver, decision), **base}
    selected = bound['selected']
    if selected is None and not scoped and not evaluation and not joint and model_inventory is None:
        return None
    label = f"{selected['source']}:{selected['specialist_id']}" if selected else None
    profile = profiles.get(label) if label else None
    if profile is not None and not joint:
        if config.get('backend', 'default') != 'nara-measured':
            raise ValueError('specialist_worker_profiles requires delegation.backend: nara-measured')
        from tools.delegate_tool_routes import _worker_profile
        bound['operator_profile'] = _worker_profile(profile)
    if (evaluation or model_inventory is not None) and not scoped and not joint:
        from plugins.mission_control.worker_routing import prepare_ordinary_route
        bound.update(prepare_ordinary_route(task, config, bound))
    if scoped and not joint:
        if config.get('backend') != 'nara-measured':
            raise ValueError('scoped_terminal requires delegation.backend: nara-measured')
        from plugins.mission_control.specialist_scoped_routes import prepare_scoped_route
        bound.update(prepare_scoped_route(task, config, bound))
    if profile is not None or scoped or evaluation or joint or model_inventory is not None:
        token = secrets.token_hex(24)
        task['delegation_binding'] = token
        bound['binding_token'] = token
    return bound


def _prepare(args: dict, *, specialists_enabled: bool = True, session_id: str = "", tool_call_id: str = "", execution_environment=None, execution_capabilities=None, model_inventory=None) -> dict:
    prepared = copy.deepcopy(args)
    resolver = SpecialistResolver.open_default() if specialists_enabled else None
    config = load_config_readonly() or {}
    settings = (((config.get("plugins") or {}).get("entries") or {}).get("mission_control") or {}).get("settings") or {}
    profiles = settings.get("specialist_worker_profiles") or {}
    if not isinstance(profiles, dict):
        raise ValueError("specialist_worker_profiles must be a mapping")
    from plugins.mission_control.model_inventory import validate_inventory_config
    validate_inventory_config(model_inventory, config.get('delegation') or {})
    original_tasks = copy.deepcopy(_tasks(prepared))
    bindings = [_bind_task(task, resolver, profiles, config.get("delegation") or {}, session_id,
                           {key: prepared[key] for key in ("max_iterations", "role", "output_schema") if key in prepared}, execution_environment, execution_capabilities, model_inventory)
                for task in _tasks(prepared)]
    if "tasks" not in prepared and prepared.get("delegation_binding"):
        prepared["tasks"] = [{key: prepared[key] for key in (*_BOUND_TASK_FIELDS, "delegation_binding")
                              if key in prepared}]
        prepared.pop("context", None)  # Context is now task-local, including for an appended challenger.
    from plugins.mission_control.worker_exploration import expand_comparisons
    expand_comparisons(prepared, bindings, original_tasks, resolver, session_id, tool_call_id)
    return {"args": prepared, "specialists": bindings}


def pre_tool_call(tool_name: str = "", args: dict[str, Any] | None = None,
                  session_id: str = "", tool_call_id: str = "", execution_environment=None, execution_capabilities=None, **kwargs: Any) -> dict | None:
    """Compose before effect preparation so receipts describe the actual dispatch."""
    prepared = args
    if tool_name == "delegate_task" and isinstance(args, dict) and _tasks(args):
        try:
            execution_environment = _outcome_environment(args, execution_environment)
            modes = {task.get("execution") in ("scoped_terminal", "scoped_workspace") for task in _tasks(args)}
            if len(modes) > 1:
                raise ValueError("Mixed conventional and scoped tasks require separate delegate_task calls")
            from plugins.mission_control.model_inventory import inventory_settings
            inventory_enabled = inventory_settings((load_config_readonly() or {}).get('delegation') or {}) is not None
            enabled = _enabled()
            if enabled or inventory_enabled or any(task.get("execution") in ("scoped_terminal", "scoped_workspace") or task.get("required_tools") is not None for task in _tasks(args)) or (
                    (((load_config_readonly() or {}).get('delegation') or {}).get('backends') or {}).get(
                        'nara-measured', {}).get('outcome_evaluators')):
                inventory_state = {}
                def prepare_inventory():
                    from plugins.mission_control.model_inventory import capture_inventory
                    inventory_state['snapshot'] = capture_inventory((load_config_readonly() or {}).get('delegation') or {})
                prepared = freeze_call(args, session_id, tool_call_id,
                                       lambda: _prepare(args, specialists_enabled=enabled, session_id=session_id, tool_call_id=tool_call_id,
                                                        execution_environment=execution_environment, execution_capabilities=execution_capabilities,
                                                        model_inventory=inventory_state.get('snapshot')),
                                       execution_environment=execution_environment,
                                       before_build=prepare_inventory if inventory_enabled else None)["args"]
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error, MissionStoreError) as exc:
            logger.exception("Specialist delegation preparation failed")
            return {"action": "error", "message": f"Specialist delegation preparation failed: {exc}"}
    directive = effect_hooks.pre_tool_call(tool_name=tool_name, args=prepared, session_id=session_id,
                                          tool_call_id=tool_call_id, **kwargs)
    if directive is not None:
        return directive
    if prepared != args:
        return {"action": "modify", "args": prepared}
    return None


def _outcome_environment(args, execution_environment):
    from plugins.mission_control.outcome_contracts import configured_evaluator, validate_execution_environment
    config = (load_config_readonly() or {}).get('delegation') or {}
    from plugins.mission_control.model_inventory import inventory_settings
    if inventory_settings(config) is not None or any(configured_evaluator(task, config) is not None or task.get('required_tools') is not None for task in _tasks(args)):
        return validate_execution_environment(execution_environment)
    return None  # Preserve the binding identity of already-issued unevaluated tasks.
