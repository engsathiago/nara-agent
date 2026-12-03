"""The cloud planner keeps its credential out of the owned action receipt."""

import json

from evals.native_mouse.llm_cloud_action_gate import MODEL, model_plan
from evals.native_mouse.run_gate import EXPECTED, TITLE, validate_owned_plan


def test_cloud_planner_uses_one_agent_call_and_seals_only_the_owned_plan(tmp_path, monkeypatch):
    import run_agent

    profile = tmp_path / 'profile'
    profile.mkdir()
    credential = tmp_path / 'credential.env'
    credential.write_text('OLLAMA_API_KEY=synthetic-private-key\n')
    monkeypatch.setenv('NARA_HOME', str(profile))
    monkeypatch.setenv('NARA_CLOUD_PROBE_ENV_FILE', str(credential))
    capture = {'width': 800, 'height': 544, 'elements': [
        {'index': 0, 'role': 'AXWindow', 'label': TITLE, 'bounds': [180, 530, 400, 272]},
        {'index': 1, 'role': 'AXTextField', 'label': 'fixture-input', 'bounds': [209, 661, 342, 32]},
        {'index': 2, 'role': 'AXButton', 'label': 'Record', 'bounds': [209, 712, 122, 36]},
        {'index': 3, 'role': 'AXWindow', 'label': 'Personal Notes', 'bounds': [0, 0, 100, 100]},
    ]}

    class Agent:
        provider = 'ollama-cloud'
        model = MODEL
        session_api_calls = 1
        session_cost_status = 'unknown'

        def __init__(self, **kwargs):
            assert kwargs['api_key'] == 'synthetic-private-key'
            assert kwargs['skip_context_files'] and kwargs['save_trajectories'] is False

        def run_conversation(self, prompt):
            assert 'Personal Notes' not in prompt
            return {'completed': True, 'final_response': json.dumps({'actions': [
                {'action': 'click', 'coordinate': [400, 294]},
                {'action': 'type', 'text': EXPECTED},
                {'action': 'click', 'element': 2}]})}

        def close(self):
            pass

    monkeypatch.setattr(run_agent, 'AIAgent', Agent)
    proposal = model_plan(tmp_path, capture)
    assert validate_owned_plan(proposal['actions'], capture, capture['elements'][1], capture['elements'][2])
    assert proposal['receipt']['api_calls'] == 1
    assert 'synthetic-private-key' not in json.dumps(proposal)
    assert 'synthetic-private-key' not in (tmp_path / 'model-response.txt').read_text()
