# Treino acústico experimental “Ei, Nara” — 29/11/2026

A bancada `evals/voice_presence/train_synthetic.py` sintetizou fala em três vozes pt-BR para desenvolvimento, extraiu embeddings pelo provedor openWakeWord, treinou um classificador e converteu o resultado em TFLite. Três execuções, incluindo repetição no checkout principal após a refatoração, produziram os mesmos 6.064 bytes, SHA-256 `e867d736f4363c59c28f25a7cba60fbe4420667329fc07cf16ce8f18b6580d01`. A repetição manteve as mesmas decisões por frase. O replay usou `tools.wake_word._build_engine` da Nara com entrada PCM, sensibilidade 0,6 e confirmação de três quadros.

Em duas outras vozes sintéticas, o detector acionou em 2/4 frases positivas e 1/8 negativas. O relatório por frase está em `research/evidence/NARA_SYNTHETIC_WAKE_TRAINING_2026-11-29.json`. O modelo experimental ficou em `/private/tmp/nara-ww-training-runtime-d740/ei_nara_synthetic.tflite` e não foi configurado como padrão, distribuído no app ou tratado como pronto.

Esse ensaio prova o caminho de treino, conversão, carregamento e replay no motor real, mas a taxa observada é insuficiente. A promoção continua condicionada ao dataset humano reservado (pelo menos 100 positivos reais e oito horas negativas), avaliação no hardware alvo, 95% de detecção e até um falso disparo.
