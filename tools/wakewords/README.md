# Nara wake word artifacts

The product phrase is **“Ei, Nara”**. Its acoustic model still needs training and a Portuguese
benchmark. Nara intentionally ships without a product-specific detector instead of relabeling an
unrelated acoustic model.

To enable openWakeWord, set `wake_word.openwakeword.model` to an explicit `.tflite` path after
training and validation. The model label, displayed phrase and evaluation must agree. The runtime
is provided by [pyopen-wakeword](https://github.com/rhasspy/pyopen-wakeword); code, feature-model
and detector licenses must be checked separately before redistribution.

Porcupine is another optional local detector. A Portuguese custom `.ppn` needs
the matching `.pv` language model as `wake_word.porcupine.model_path` and a
Picovoice access key. The phrase shown by Nara does not change either model's
acoustic target. See the [wake word guide](../../website/docs/user-guide/features/wake-word.md).
