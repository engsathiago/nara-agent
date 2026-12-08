# Dados privados para “Ei, Nara”

Esta bancada reúne gravações **reais** e produz `holdout.json` para
`evals.voice_presence.benchmark`. Não ativa o microfone sozinha, não treina
um modelo e não muda a configuração de wake word da Nara. Todos os comandos
exigem `--root`; use uma pasta privada **fora do checkout Git**. Os arquivos
de áudio ficam em modo `0600` e a pasta em `0700`.

## Gravar de modo explícito

Use IDs fictícios para pessoa e sessão. Cada chamada `record` abre o microfone
somente pelo tempo pedido (de 1 a 600 s) e grava mono PCM16 a 16 kHz. Para a
frase positiva, diga “Ei, Nara” uma vez por arquivo. Para negativos, grave
fala, ruído, TV e uso comum **sem** a frase. Revise e rotule manualmente os
clipes; o script não identifica se a frase foi dita.

```sh
source ./activate
python -m evals.voice_presence.dataset record \
  --root "$HOME/Nara-Wake-Privado" --label positive \
  --speaker pessoa-a --session sala-dia-01 --split development \
  --scenario "perto do microfone" --seconds 4

python -m evals.voice_presence.dataset record \
  --root "$HOME/Nara-Wake-Privado" --label negative \
  --speaker pessoa-b --session sala-dia-02 --split holdout \
  --scenario "TV e conversa" --seconds 600
```

O caminho de captura usa `sounddevice.rec(..., blocking=True, dtype='int16')`,
documentado pela [API oficial do python-sounddevice](https://python-sounddevice.readthedocs.io/en/latest/api/convenience-functions.html#sounddevice.rec).
Ele reaproveita o carregamento lazy de `tools.voice_mode`, que habilita o extra
opcional `audio-io` pelo gerenciador de pacotes da Nara. Se esse carregamento
não puder ser feito no ambiente atual, execute `nara pm install --extra audio-io`
e repita o comando; não use `pip` direto no ambiente gerenciado.
Se o dispositivo não aceitar 16 kHz ou não houver permissão de microfone,
o comando falha sem adicionar clipe ao catálogo. Não execute `record` em
segundo plano como serviço.

Também é possível importar um WAV já gravado, sem conversão silenciosa:

```sh
python -m evals.voice_presence.dataset add \
  --root "$HOME/Nara-Wake-Privado" --file /caminho/clip.wav \
  --label positive --speaker pessoa-c --session cozinha-dia-03 \
  --split holdout --source-kind imported_real \
  --scenario "distante com ruído"
```

`imported_real` é uma declaração do operador, não uma prova automática da
origem. Use `synthetic` para TTS; clipes sintéticos podem apoiar desenvolvimento,
mas bloqueiam o holdout real. O catálogo rejeita PCM duplicado, silêncio quase
total, formato incorreto, hash alterado e caminhos que saiam da pasta privada.

## Separar desenvolvimento e prova

Escolha `development` ou `holdout` **antes** de experimentar modelos. Nenhum
`speaker_id` ou `session_id` pode aparecer nos dois conjuntos. Isso exige
pessoas e sessões diferentes para uma afirmação de generalização; com uma só
voz, o relatório mostrará que falta essa prova. Varie distância, microfone,
ambiente, ruído, pronúncia e horários. Áudio com a frase acidentalmente presente
em negativos invalida a medição e deve ser removido manualmente.

```sh
python -m evals.voice_presence.dataset audit --root "$HOME/Nara-Wake-Privado"
python -m evals.voice_presence.dataset export-holdout --root "$HOME/Nara-Wake-Privado"
python -m evals.voice_presence.benchmark "$HOME/Nara-Wake-Privado/holdout.json"
```

`audit` só marca `promotion_dataset_ready` após pelo menos 100 positivos reais,
8 horas de negativos reais e isolamento sem problemas. Ainda falta instalar
um **detector próprio** e passar o benchmark de pelo menos 95% de detecção e
até um falso disparo; o benchmark lê somente o holdout exportado. O SHA-256 de
PCM em cada clipe permite revalidar bytes antes de qualquer medição. Para
`promotion_ready`, o benchmark exige o manifesto v2 exportado pelo coletor,
confere o SHA-256 do catálogo privado e repete a auditoria de origem e splits.
Manifestos escritos à mão continuam servindo a diagnósticos, mas não podem
promover o detector. O campo `imported_real` continua sendo uma declaração
humana de origem; a revisão do áudio e a escolha antecipada do holdout são
indispensáveis. O relatório inclui o hash do manifesto para ligar a medição ao
conjunto avaliado.

Para medir a latência acústica, ouça cada positivo e marque o segundo em que
termina a fala de “Ei, Nara”, contado do início do WAV. É uma anotação humana;
o script não consegue deduzir a borda da frase. Depois reexporte o manifesto:

```sh
python -m evals.voice_presence.dataset annotate-end \
  --root "$HOME/Nara-Wake-Privado" --id ID_DO_CLIPE --seconds 1.25
python -m evals.voice_presence.dataset export-holdout --root "$HOME/Nara-Wake-Privado"
```

O benchmark mede o primeiro disparo menos esse instante e informa p50/p95
apenas sobre positivos detectados e anotados, além da cobertura das anotações.
Sem marcações, a latência aparece como `null` e a promoção fica bloqueada.
O relatório também fixa SHA-256 do modelo TFLite, hash dos parâmetros não
secretos (provedor, frase, sensibilidade, quadros de confirmação) e perfil
do hardware e sistema operacional. A proveniência só fica verificada com
modelo explícito do openWakeWord; ainda é necessário revisar os dados humanos
e executar o replay no Mac alvo.

O [README oficial do openWakeWord](https://github.com/dscripka/openWakeWord/blob/main/README.md#training-new-models)
descreve geração sintética de positivos e coleta de negativos para treinar.
Na documentação consultada em 29/11/2026, o projeto declara suporte principal
ao inglês, então gerar um `.tflite` com a string “Ei, Nara” **não** demonstra
desempenho PT-BR. Treino, licença de redistribuição, compatibilidade com o
runtime atual e validação no Mac real permanecem gates separados.

## Ensaio sintético local de reconhecimento de fala

O ensaio exige macOS com uma voz pt_BR instalada, ffmpeg no PATH, o pacote
Python opcional faster-whisper e um snapshot CTranslate2 já disponível.
Para instalar a dependência de ASR no ambiente da Nara, execute
`nara pm install --extra stt-whisper`. Com os pré-requisitos em disco,
rode sem microfone, conexão ou credenciais:

```sh
scripts/nara-python -m evals.voice_presence.synthetic_asr --model-dir /caminho/snapshot \
  --voice Luciana --voice 'Eddy (Português (Brasil))'
```

O ensaio sintetiza duas falas positivas e quatro negativas por voz, inclui
nomes parecidos e registra a transcrição, o tempo de processamento de cada
arquivo e a correspondência das duas primeiras palavras com “Ei, Nara”.
O áudio temporário é descartado. O resultado caracteriza o reconhecimento
de fala de arquivos completos. A promoção do detector acústico contínuo
depende do holdout real acima.

### Classificador acústico experimental com fala sintética

Em um Mac Apple Silicon com as vozes pt_BR indicadas em `train_synthetic.py`,
`say`, FFmpeg e Python 3.12, rode na raiz do repositório:

```sh
python3.12 -m venv /tmp/nara-treino-env
/tmp/nara-treino-env/bin/pip install tensorflow==2.20.0 pyopen-wakeword==1.1.0 numpy==2.5.5
/tmp/nara-treino-env/bin/python -m evals.voice_presence.train_synthetic /tmp/nara-treino-01
```

O diretório de saída deve ser novo. O script sintetiza as frases, extrai os
embeddings do provedor, ajusta um classificador e exporta
`ei_nara_synthetic.tflite`. O replay usa o motor openWakeWord da Nara com
duas vozes sintéticas reservadas. O `report.json` inclui o SHA-256 do modelo
e as decisões por frase. O resultado é experimental. A promoção depende do
benchmark com vozes humanas e áudio ambiente descrito acima.

### Treino experimental com gravações reais de desenvolvimento

Depois de registrar clipes **reais** nos dois splits, revisar manualmente os
rótulos e anotar o fim da frase em cada positivo de `development`, use o mesmo
ambiente isolado Python 3.12 acima:

```sh
/tmp/nara-treino-env/bin/python -m evals.voice_presence.train_development \
  --root "$HOME/Nara-Wake-Privado" --output "$HOME/Nara-Wake-Modelo-01"
```

O diretório de saída deve ser novo e fica privado. O script audita o catálogo,
rejeita vazamento de pessoa/sessão entre os splits e alterações de PCM; só
extrai embeddings dos clipes reais de `development`. Clipes sintéticos nesse
split são ignorados. O `holdout` é verificado pela auditoria, mas seu áudio
nunca entra no ajuste do classificador. Negativos longos têm amostragem
determinística limitada para manter o treino viável. O resultado é
`ei_nara_development.tflite` com `report.json`, hash do catálogo e do modelo.
O relatório fixa `promotion_ready=false` e não mede desempenho. A licença das
gravações importadas e a origem real declarada pelo operador precisam ser
revisadas antes de qualquer distribuição do modelo.

Para avaliar, configure `wake_word.provider: openwakeword` e
`wake_word.openwakeword.model` com o caminho absoluto desse TFLite no perfil de
teste e execute o benchmark do `holdout.json`. O limiar, os quadros de
confirmação e o hardware entram no relatório do benchmark. Não ative a
escuta contínua como função aprovada até o gate acústico real passar.

## Interrupção de fala na mesma missão (ensaio opt-in)

Em macOS com `say`/Luciana, FFmpeg e Ollama com `qwen3.5:4b` instalado, use um
`NARA_HOME` descartável. No checkout de desenvolvimento, instale o extra local
de STT com o PM do próprio checkout antes do ensaio:

```sh
export NARA_HOME=/tmp/nara-voice-barge-profile
scripts/run-in-nara-env python -m pm.cli install --extra stt-whisper
scripts/nara-python -m evals.voice_presence.run_barge_in_gate \
  --profile "$NARA_HOME" --output /tmp/nara-voice-barge-run-01
```

Escolha um diretório de saída novo. O script gera dois WAVs, transcreve ambos
com o STT local, passa as falas pelo agente e pelo TTS real, e substitui apenas
as entradas/saídas dos dispositivos: dispara a interrupção quando o primeiro
áudio começa, cancela o turno e a reprodução, e submete a correção na mesma
sessão e missão. `result.json` registra hashes, transcrições, identificadores,
ordem dos eventos e estado interrompido. O ensaio não usa microfone ou
alto-falantes; não mede detecção acústica, eco ou latência de hardware.
