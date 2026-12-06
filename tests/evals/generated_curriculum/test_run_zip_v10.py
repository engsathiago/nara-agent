"""The Cloud teaching meter must refuse excess and unmetered inference."""

from io import BytesIO
import json

import httpx

from evals.generated_curriculum import run_zip_v10 as study


class _Opener:
    def __init__(self, payload):
        self.payload = payload

    def open(self, _request, timeout):
        assert timeout > 0
        return BytesIO(json.dumps(self.payload).encode())


def _send(endpoint):
    with httpx.Client(trust_env=False, timeout=3) as client:
        return client.post(endpoint + "/chat/completions", json={"model": study.TEACHER,
            "messages": [{"role": "user", "content": "x"}]})


def test_teacher_meter_stops_after_two_measured_calls(monkeypatch):
    payload = {"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
               "usage": {"prompt_tokens": 100, "completion_tokens": 2}}
    monkeypatch.setattr(study, "build_opener", lambda _proxy: _Opener(payload))
    with study.Meter() as meter:
        assert [_send(meter.endpoint).status_code for _ in range(3)] == [200, 200, 429]
    assert meter.input_used == 200
    assert meter.denied == 1
    assert len(meter.calls) == 2


def test_teacher_meter_rejects_missing_usage(monkeypatch):
    payload = {"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]}
    monkeypatch.setattr(study, "build_opener", lambda _proxy: _Opener(payload))
    with study.Meter() as meter:
        assert _send(meter.endpoint).status_code == 502
    assert meter.calls[0]["status"] == "unverified"
