# Gate local de aprendizado por áudio e vídeo

Esta bancada opt-in roda o pipeline existente da Nara sobre um arquivo local.
O relatório registra SHA-256 do original, transcrição, OCR dos quadros,
instantes e erros parciais. Quando um modelo local é informado, a Nara pode
gerar uma **candidata inativa** com citações da fonte. Uma avaliação reservada
opcional mede transferência; a bancada nunca executa `learn-promote`.

Na raiz do projeto:

```sh
scripts/nara-python -m evals.media_live_gate.run \
  --media /caminho/video.mp4 --modality video \
  --output /private/tmp/nara-media-ensaio-01
```

Para estudar e avaliar, forneça um modelo Ollama instalado, um objetivo e casos
congelados com um avaliador executável:

```sh
scripts/nara-python -m evals.media_live_gate.run \
  --media /caminho/video.mp4 --modality video \
  --model qwen3.5:4b --objective 'Aprender o procedimento mostrado' \
  --cases-file /caminho/cases.json --evaluator /caminho/evaluator.py \
  --development-case desenvolvimento \
  --output /private/tmp/nara-media-ensaio-02
```

`--transcript` aceita uma transcrição humana identificada como fornecida. Ela
não conta como transcrição local no gate. Sem STT local instalado, um vídeo
pode ter OCR válido e permanecer com extração incompleta. `promotion_ready`
exige áudio transcrito localmente, OCR no vídeo e transferência aprovada;
ainda assim não ativa a skill. Componente, modelo e casos reais precisam ser
medidos antes de afirmar aprendizado. O comando sai com código 1 enquanto
esse gate não passar. Os artefatos ficam no `--output`; a mídia original é
copiada ao perfil temporário e deve ser apagada quando a revisão terminar.

Teste da composição do gate:

```sh
scripts/run_tests.sh tests/evals/media_live_gate/test_run.py
```

## STT local no macOS com o PM da Nara

O extra `stt-whisper` já está fixado no `pyproject.toml` e no `uv.lock`.
Para este ensaio, ele foi instalado em um ambiente descartável, sem alterar o
runtime principal da Nara:

```sh
scripts/nara-python -m pm.build_env --source . \
  --out /private/tmp/nara-media-stt-env --extra stt-whisper
HF_HUB_OFFLINE=1 /private/tmp/nara-media-stt-env/bin/python \
  -m evals.media_live_gate.run \
  --media /caminho/video.mp4 --modality video \
  --output /private/tmp/nara-media-ensaio-stt
```

`HF_HUB_OFFLINE=1` exige que o modelo Whisper esteja no cache local. Se não
estiver, retire essa variável para a primeira aquisição e registre a revisão
do modelo usado. `--stt-model` aceita um nome ou caminho de snapshot local;
o padrão é `base`. O modelo Ollama de estudo é configurado separadamente por
`--model`. O ambiente PM deve ser novo; não reutilize um diretório parcialmente
criado por uma instalação interrompida.

O ensaio de 29/11/2026 usou `faster-whisper 1.2.1`, `av 18.1.0` e o modelo
`Systran/faster-whisper-base` do snapshot
`ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66` (SHA-256 do `model.bin`:
`d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9`).
O vídeo de 6,14 segundos tinha fala sintetizada por `say -v Luciana` e um
quadro local com `github.com/ggml-org/whisper.cpp`. A transcrição retornou
literalmente: “Para verificar o projeto, abra o repositório e confira a versão
antes de instalar.” O OCR macOS Vision encontrou o repositório na tela.
`real_extraction_2026_11_29.json` registra o gate de extração como verdadeiro.

Com `qwen3.5:4b`, `learn-media-study` produziu uma candidata inativa e
`real_study_2026_11_29.json` registra seu ID e hash do recibo. A candidata
inclui um erro de redação (“Abaia”). O gate de promoção ficou falso e nenhuma
skill foi ativada. A avaliação reservada abaixo não encontrou melhoria.

## Transferência reservada da candidata de demonstração

`repository_cases.json` contém um caso de desenvolvimento e dois casos
reservados com nomes e versões diferentes. Eles são **instantâneos
sintéticos**, não verificações de releases reais no GitHub. O avaliador
`repository_evaluator.py` dá ao mesmo `qwen3.5:4b` os registros de cada caso
com e sem os passos da candidata; a regra de decisão fica no oráculo, fora do
prompt. Nenhum instalador ou comando do repositório é executado.

Para repetir no perfil descartável criado pelo estudo acima:

```sh
NARA_HOME=/private/tmp/nara-media-gate-study-b/profile \
  /private/tmp/nara-media-stt-env-20261129-b/bin/python \
  -m nara_cli.main mission learn-evaluate 42ca340d9ab5fa19cd15 \
  --cases-file evals/media_live_gate/repository_cases.json \
  --evaluator evals/media_live_gate/repository_evaluator.py \
  --development-case development --timeout 120 \
  --minimum-candidate-score 1
```

No ensaio congelado, SHA-256 dos casos
`871469c14fe24b6740be991b6552a952bb045d6ef0567e289b43435f2f41eab1`
e do avaliador
`11acf8b60c215ba907237fcc3cb7c34c5a85790083498e215a1570ec6cd17b0e`.
`real_transfer_2026_11_29.json` registrou baseline e candidata com **1,0**
em ambos os casos, ganho médio **0** e `passed=false`. Isso não demonstra
melhoria. Verificar um repositório real, sua versão e a instalação em
ambiente isolado continua fora deste ensaio.
