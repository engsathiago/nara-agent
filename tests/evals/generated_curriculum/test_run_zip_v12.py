"""The Cloud teaching meter must refuse excess and unmetered inference."""

from io import BytesIO
import json

import httpx
import pytest

from evals.generated_curriculum import run_zip_v12 as study


class _Opener:
    def __init__(self, payload):
        self.payload = payload

    def open(self, _request, timeout):
        assert timeout > 0
        return BytesIO(json.dumps(self.payload).encode())


def _send(endpoint, model=study.TEACHER, **body):
    with httpx.Client(trust_env=False, timeout=3) as client:
        return client.post(endpoint + "/chat/completions", json={"model": model,
            "messages": [{"role": "user", "content": "x"}], **body})


def test_teacher_meter_stops_after_two_measured_calls(monkeypatch):
    payload = {"model": "gpt-oss:120b", "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
               "usage": {"prompt_tokens": 100, "completion_tokens": 2}}
    monkeypatch.setattr(study, "build_opener", lambda _proxy: _Opener(payload))
    with study.Meter() as meter:
        assert [_send(meter.endpoint).status_code for _ in range(3)] == [200, 200, 429]
    assert meter.input_used == 200
    assert meter.denied == 1
    assert len(meter.calls) == 2
    assert meter.calls[0]["wire_model"] == study.TEACHER
    assert meter.calls[0]["reported_model"] == "gpt-oss:120b"


def test_teacher_meter_rejects_missing_usage(monkeypatch):
    payload = {"model": "gpt-oss:120b", "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]}
    monkeypatch.setattr(study, "build_opener", lambda _proxy: _Opener(payload))
    with study.Meter() as meter:
        assert _send(meter.endpoint).status_code == 502
    assert meter.calls[0]["status"] == "unverified"


def test_teacher_meter_rejects_unexpected_wire_model_before_inference(monkeypatch):
    monkeypatch.setattr(study, "build_opener", lambda _proxy: (_ for _ in ()).throw(AssertionError()))
    with study.Meter() as meter:
        assert _send(meter.endpoint, "gpt-oss:120b").status_code == 422
    assert meter.calls == [] and meter.denied == 1


def test_teacher_meter_rejects_unregistered_reported_model(monkeypatch):
    payload = {"model": "another-model", "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
               "usage": {"prompt_tokens": 100, "completion_tokens": 2}}
    monkeypatch.setattr(study, "build_opener", lambda _proxy: _Opener(payload))
    with study.Meter() as meter:
        assert _send(meter.endpoint).status_code == 502
    assert meter.calls[0]["status"] == "unverified"


def test_teacher_receipt_requires_all_three_identities():
    receipt = {"status": "candidate", "model": "gpt-oss:120b",
               "model_route": {"requested_model": study.TEACHER,
                               "wire_model": study.TEACHER, "reported_model": "gpt-oss:120b"}}
    calls = [{"wire_model": study.TEACHER, "reported_model": "gpt-oss:120b"}]
    study._verify_teacher_receipt(receipt, calls)
    for bad_receipt, bad_calls in (
        ({**receipt, "model_route": {**receipt["model_route"], "wire_model": "gpt-oss:120b"}}, calls),
        (receipt, [{**calls[0], "reported_model": "another-model"}]),
        (receipt, []),
    ):
        with pytest.raises(ValueError, match="route identity"):
            study._verify_teacher_receipt(bad_receipt, bad_calls)


def test_executor_meter_enforces_temperature_and_counts_tool_calls(monkeypatch):
    payload = {"model": "gpt-oss:120b", "choices": [{"finish_reason": "tool_calls",
               "message": {"content": "", "tool_calls": []}}],
               "usage": {"prompt_tokens": 100, "completion_tokens": 2}}
    sent = []

    class RecordingOpener(_Opener):
        def open(self, request, timeout):
            sent.append(json.loads(request.data))
            return super().open(request, timeout)

    monkeypatch.setattr(study, "build_opener", lambda _proxy: RecordingOpener(payload))
    with study.Meter(study.EXECUTOR_BUDGET) as meter:
        assert _send(meter.endpoint, temperature=0.8, stream=False).status_code == 200
    assert sent[0]["temperature"] == 0.0
    assert sent[0]["max_tokens"] == study.EXECUTOR_BUDGET["output_per_call"]
    assert meter.calls[0]["finish_reason"] == "tool_calls"
    assert meter.calls[0]["request_bytes"] == meter.request_bytes_used


def test_executor_rejects_streaming_and_byte_budget_before_paid_call(monkeypatch):
    monkeypatch.setattr(study, "build_opener", lambda _proxy: (_ for _ in ()).throw(AssertionError()))
    tiny = {**study.EXECUTOR_BUDGET, "total_request_bytes": 5}
    with study.Meter(tiny) as meter:
        assert _send(meter.endpoint, stream=True).status_code == 422
        assert _send(meter.endpoint, stream=False).status_code == 429
    assert meter.calls == [] and meter.denied == 2
