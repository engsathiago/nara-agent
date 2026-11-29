"""Train and replay an experimental Ei, Nara classifier on macOS synthetic speech."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import tensorflow as tf
from pyopen_wakeword import OpenWakeWordFeatures

from evals.voice_presence.synthetic_asr import CASES
from tools.wake_word import _build_engine

RATE = 16000
FRAME = 1280
WINDOW = 12
TRAIN_VOICES = ("Luciana", "Eddy (Português (Brasil))", "Flo (Português (Brasil))")
DEV_VOICES = ("Reed (Português (Brasil))", "Sandy (Português (Brasil))")
TRAIN_PHRASES = ("Ei, Nara!", "Ei Nara.", "Ei, Mara!", "Oi, Lara!", "Ei, nada!",
                 "Nara!", "Ei!", "Agora vamos sair.", "A previsão é de chuva.")


def synthesize(directory, voice, speed, phrase):
    path = directory / "utterance.aiff"
    path.unlink(missing_ok=True)
    subprocess.run(["say", "-v", voice, "-r", str(speed), "-o", str(path), phrase],
                   check=True, timeout=30)
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path),
                                   "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"],
                                  timeout=30)
    samples = np.frombuffer(pcm, dtype="<i2")
    voiced = np.flatnonzero(np.abs(samples.astype(float)) > 150)
    if not len(voiced):
        raise ValueError(f"Empty speech from {voice}")
    return np.pad(samples[:voiced[-1] + 1], (RATE, RATE // 2))


def frames(samples):
    for start in range(0, len(samples), FRAME):
        part = samples[start:start + FRAME]
        yield np.pad(part, (0, FRAME - len(part))).astype("<i2").tobytes()


def training_windows(samples, features, positive):
    features.reset()
    history = []
    end_frame = (len(samples) - RATE // 2) // FRAME
    for index, frame in enumerate(frames(samples)):
        for emb in features.process_streaming(frame):
            for vector in emb.reshape(-1, 96):
                history.append(vector)
                if len(history) >= WINDOW and index >= RATE // FRAME:
                    if not positive or end_frame <= index <= end_frame + 3:
                        yield np.array(history[-WINDOW:]), float(positive)


def export_classifier(inputs, labels, model_path):
    # A balanced ridge fit with the dual/primal system chosen by matrix size.
    x = np.asarray(inputs, dtype=np.float64).reshape(len(inputs), -1)
    y = np.asarray(labels)
    center = x.mean(axis=0)
    scale = np.maximum(x.std(axis=0), 0.1)
    weight = np.where(y > 0, 0.5 / y.sum(), 0.5 / (len(y) - y.sum()))
    design = np.column_stack(((x - center) / scale, np.ones(len(y))))
    a = design * np.sqrt(weight[:, None])
    b = (2 * y - 1) * np.sqrt(weight)
    if len(a) < a.shape[1]:
        beta = a.T @ np.linalg.solve(a @ a.T + 0.02 * np.eye(len(a)), b)
    else:
        beta = np.linalg.solve(a.T @ a + 0.02 * np.eye(a.shape[1]), a.T @ b)
    coef = beta[:-1] / scale
    bias = beta[-1] - center @ coef

    @tf.function(input_signature=[tf.TensorSpec([1, WINDOW, 96], tf.float32)])
    def predict(window):
        flat = tf.reshape(window, [1, WINDOW * 96])
        logits = tf.linalg.matvec(flat, tf.constant(coef, tf.float32)) + float(bias)
        return tf.math.sigmoid(4.0 * logits)

    converter = tf.lite.TFLiteConverter.from_concrete_functions([predict.get_concrete_function()])
    model_path.write_bytes(converter.convert())


def _fit_inputs(directory, features):
    inputs, labels = [], []
    for voice in TRAIN_VOICES:
        for speed in (145, 185, 215):
            for phrase in TRAIN_PHRASES:
                samples = synthesize(directory, voice, speed, phrase)
                for window, label in training_windows(samples, features, phrase in TRAIN_PHRASES[:2]):
                    inputs.append(window)
                    labels.append(label)
    return inputs, labels


def _replay(model, directory):
    results = []
    for voice in DEV_VOICES:
        for phrase, expected in CASES:
            samples = synthesize(directory, voice, 165, phrase)
            model.reset()
            detected = False
            for frame in frames(samples):
                if model.process(np.frombuffer(frame, dtype="<i2")):
                    detected = True
            results.append(dict(voice=voice, phrase=phrase, expected=expected,
                                detected=detected))
    return results


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    model_path = output / "ei_nara_synthetic.tflite"
    features = OpenWakeWordFeatures.from_builtin()
    try:
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            inputs, labels = _fit_inputs(directory, features)
            export_classifier(inputs, labels, model_path)
            model = _build_engine({"provider": "openwakeword", "capture": "client",
                                   "sensitivity": 0.6, "confirmation_frames": 3,
                                   "openwakeword": {"model": str(model_path)}})
            try:
                results = _replay(model, directory)
            finally:
                model.close()
    finally:
        features.close()
    report = dict(kind="nara.voice.synthetic_training", promotion_ready=False,
                  sha256=hashlib.sha256(model_path.read_bytes()).hexdigest(),
                  train_voices=TRAIN_VOICES, dev_voices=DEV_VOICES, training_windows=len(labels),
                  positive_windows=int(sum(labels)), threshold=0.6, confirmation_frames=3,
                  results=results)
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for experimental model and metrics")
    run(parser.parse_args().output)
