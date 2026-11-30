# Entrega nativa de arquivos entre especialistas — 30/11/2026

A prova controlada passou no commit **`17da57f6a0fbd9dea073fb613981f4875f50593a`**.
O launcher confirmou o mesmo HEAD antes e depois da execução. Foram usados o `AIAgent`,
`delegate_task`, a seleção Legião, o executor Docker scoped v2, os manifestos canônicos e o
avaliador por processo existentes. As respostas dos modelos vieram de HTTP controlado:
**zero chamadas a LLM real**, sem afirmação de aprendizado ou ganho geral de qualidade.

## Trabalho executado

Um líder coordenou três etapas sequenciais de um importador CLI CSV→JSON:

| Etapa | Especialista/modelo controlado | Ferramentas reais | Entrega |
|---|---|---|---|
| Especificação | `csv_spec` / `workspace-spec-model` | Perfil `file`; leu a memória concedida e escreveu arquivo | `spec.json` |
| Implementação | `csv_code` / `workspace-code-model` | Perfil `terminal`; leu o arquivo autorizado da entrega anterior e escreveu código | `converter.py` |
| Revisão | `csv_review` / `workspace-review-model` | Perfil `file+terminal`; leu e executou o conversor | `converter.py`, `report.json` |

Os arquivos foram produzidos por chamadas reais de ferramentas dentro dos workers. O harness
não preencheu a entrega no armazenamento do host. As três entregas completas têm worker IDs,
delivery IDs e manifestos distintos; cada consumidor recebeu somente os arquivos autorizados
da entrega anterior. A reutilização de bytes idênticos não substitui a identidade do produtor.

## Resultado observado

Todos os **10 checks** do fixture passaram:

- Três modelos distintos, três autoridades de produtor distintas e três entregas completas.
- Cadeia de handoff comprovada pelos IDs e hashes dos manifestos.
- Três avaliações independentes aprovadas, usando o oráculo privado do avaliador.
- Replay normal e após reconstrução do pai: **zero HTTP novo, zero nova avaliação e estado
  canônico de artefatos/entregas/grades inalterado**.
- Fonte adulterada, entrega parcial, origem em outra missão e fonte revogada foram recusadas
  antes da inferência: zero HTTP, zero avaliação e nenhuma nova entrega nesses pedidos.
- O worker intencionalmente incompleto gerou uma entrega `partial`, sem nota de sucesso.
- Zero contêineres de workers remanescentes.

Houve **26 requisições HTTP controladas**: 17 de chat e 9 de metadados. O líder fez 8 chamadas;
os workers fizeram 9 no total, incluindo a execução parcial. Foram registradas três avaliações
e três manifestos completos. A inspeção read-only do journal confirmou **quatro starts e quatro
stops reconhecidos**, incluindo o worker parcial; não restou stop aguardando confirmação.

## Avaliação dos arquivos e isolamento do código recebido

O `ProcessEvaluator` recebeu os bytes verificados da entrega, não apenas a resposta textual do
worker. A especificação foi comparada ao contrato privado. Para o código e a revisão, o
avaliador executou cinco casos cada: campos entre aspas com Unicode, somente cabeçalho,
coluna ausente, inteiro inválido e número não finito.

Cada execução do código recebido usou um contêiner separado. O processo confiável enviou
somente o código e o CSV daquele caso; os resultados esperados permaneceram fora do contêiner.
A inspeção real do Docker confirmou, nos **10 contêineres do avaliador**:

- Rede `none`, nenhum mount do host e raiz somente leitura.
- Usuário `65534:65534`, diretório de trabalho temporário e imagem fixada por digest.
- Remoção confirmada após cada caso.

A imagem foi `python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`,
no daemon Colima local `nara-eval`. Esse isolamento pertence ao avaliador específico do CSV;
`ProcessEvaluator` não é, por si só, um sandbox genérico para qualquer código.

## Evidência preservada

O arquivo [manifest.json](evidence/workspace-handoff-2026-11-30/manifest.json) registra hashes
SHA-256 dos bytes originais e dos arquivos gzip. Foram preservados:

- [Resultado bruto](evidence/workspace-handoff-2026-11-30/result.json.gz), contendo requisições
  controladas, recibos, observações de execução, casos sintéticos e provas do avaliador.
- [Log da execução](evidence/workspace-handoff-2026-11-30/run.log.gz).
- [Auditoria complementar](evidence/workspace-handoff-2026-11-30/audit.json), incluindo os ACKs.

SHA-256 do resultado descomprimido:
`f0d16ae93e6c40c32d1159fa13296c0638e2e75433183fa39b56a89a1a8f4234`.

O ambiente do launcher foi limitado a PATH/LANG/TZ/TMPDIR e HOME/NARA_HOME sintéticos,
com o checkout no PYTHONPATH. Não foram usadas credenciais de nuvem. A inspeção do arquivo
não encontrou formatos de chave privada/API; os marcadores sintéticos de oráculo, contexto do
host e prefill do pai não aparecem nas chamadas dos filhos. O contexto do líder inclui o
`NARA.md` do próprio repositório, com seus caminhos locais já documentados. O socket Docker
aparece como configuração explícita; não foi montado nos contêineres sujeitos à avaliação.
Não foram arquivados bancos de perfil nem arquivos pessoais.

O primeiro diagnóstico também passou, mas o checkout mudou durante aquela execução
(`d85f896426` → `173dfad`); ele não é usado como prova de um HEAD exato. A evidência acima
vem da segunda execução, estável, já com o protocolo de confirmação integrado.

## Limites e reprodução

A retomada reconstruiu o objeto `AIAgent` e restaurou a mesma sessão/missão persistida; não
simulou transferência para uma sessão com outro ID, nem reiniciou todo o processo do líder.
Transferência entre novas sessões ou missões depende de um contrato explícito de autorização
ainda pendente. O handoff demonstrado é sequencial, sem afirmação de equipe paralela ou ganho
de velocidade. Modelos, metadados e decisões HTTP foram controlados: esta prova não substitui
um piloto com LLM real, uma avaliação cega de qualidade ou o restante do contrato de autonomia.

Reprodução com um perfil sintético novo e runtime existente:

```sh
PYTHONPATH=<checkout> <runtime-python> -m evals.workspace_handoff.run \
  --output <diretorio-novo> \
  --image python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 \
  --docker-host <socket-local-explicito>
```

O contrato e o harness estão em `evals/workspace_handoff/README.md`. A instalação em VPS
permanece uma etapa posterior e não foi necessária para esta execução local.
