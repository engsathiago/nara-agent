"""The displayed Nara phrase must compile into a real Sherpa keyword."""

import sys
import types
from pathlib import Path

from tools import wake_word as ww
from tools import wake_word_engines as engines


def test_sherpa_compiles_punctuated_nara_phrase(tmp_path, monkeypatch):
    model = tmp_path / "kws"
    model.mkdir()
    for name in ("tokens.txt", "bpe.model", "encoder-test.onnx", "decoder-test.onnx", "joiner-test.onnx"):
        (model / name).touch()
    monkeypatch.setattr(engines, "_ensure_dep", lambda feature, cfg: None)
    monkeypatch.setattr(engines, "_ensure_sherpa_model", lambda: model)
    monkeypatch.setattr(ww, "_active_profile_name", lambda: "default")
    monkeypatch.setattr(ww, "enrolled_profile_phrases", dict)
    observed = {}

    def text2token(phrases, **_kwargs):
        observed["phrases"] = phrases
        return [["▁E", "I", "▁NA", "RA"]] if phrases == ["EI NARA"] else [[]]

    def spotter(**kwargs):
        observed["keywords"] = Path(kwargs["keywords_file"]).read_text(encoding="utf-8")
        return types.SimpleNamespace(create_stream=lambda: object())

    fake = types.ModuleType("sherpa_onnx")
    fake.text2token = text2token
    fake.KeywordSpotter = spotter
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)
    engine = engines._SherpaKwsEngine({"provider": "sherpa", "phrase": "Ei, Nara",
                                      "profile_routing": False, "sherpa": {"model_dir": str(model)}})
    try:
        assert observed["phrases"] == ["EI NARA"]
        assert observed["keywords"] == "▁E I ▁NA RA @EI_NARA\n"
    finally:
        engine.close()
