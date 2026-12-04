# ZIP nativo v9 — pré-registro sem inferência reservada

## Evidência de desenvolvimento

No commit `df5fe6fa1cceefc92c8e446d07ae3ba1fc5fa175`, duas execuções sem candidata em perfis e contêineres distintos produziram JSON válido, nomes corretos, inclusive uma duplicata, e um diretório. O total correto era 17 bytes. As execuções registraram 26 e 0 bytes, respectivamente, e receberam nota 0. As duas encerraram normalmente, com cinco chamadas ao modelo e quatro chamadas e respostas de terminal por execução. O erro no campo de bytes se repetiu. Os recibos não identificam uma causa única. A primeira execução levou 54,818 s e a segunda, 35,608 s. O recibo bruto local tem SHA-256 `f9f5fcaa4c8da1d5a13ea5d9f56b771aa5be282de8bcac327a3277831daffd36`.

O avaliador de desenvolvimento só relaxou a rejeição de nomes duplicados no validador de entrada. O compilador ZIP, o oráculo que lê os registros e o comparador de JSON conservaram a lógica existente. O SHA-256 do avaliador exportado para o diagnóstico foi `c43959dc22a0e35649e7f386dabae68b4b84f999fffcc8d66047ff8ab00e37de`. Nenhum caso das versões v1 a v8 foi usado.

## Hipótese e material congelado

Uma candidata estudada que preserve a identidade de cada registro individual ao somar bytes pode melhorar o relatório de um ZIP com nomes repetidos. A fonte para a geração será o texto obtido por `inspect.getsource` de `ZipFile.infolist`, `ZipFile.getinfo`, `ZipInfo.is_dir` e `ZipInfo.__init__`, nessa ordem, juntando os resultados com dois caracteres de nova linha e codificando em UTF-8. A referência no Python 3.14.9 deste ensaio tem SHA-256 `14b643a9323c8d73a9d5f0b8b420256d5915fc639a15ea43b708dd6b9162e97f`. A fonte não inclui casos nem resultados esperados.

O [painel v9](../evals/generated_curriculum/zip_metadata_v9_preregistered.json) tem SHA-256 `3f4f3ab20ace122fe6874b0855d11ad70ae8ff965d4f332128324698ffbc5f63`. Os três casos têm nomes, conteúdo e estruturas distintos. O painel declara separadamente os resultados esperados. Antes de executar um modelo, o oráculo nativo reproduziu todos os valores esperados e rejeitou tanto a deduplicação quanto a alteração de um byte no total. Os ZIPs gerados têm as seguintes identidades.

| Canal | SHA-256 do ZIP |
| --- | --- |
| Prática | `b97e8f99be0bcb7ac8c58bf71d5cf70bbc455e5a66beee56bd7b3fd4c8268b8a` |
| Transferência | `9e5660dce3d3a5c3bd26806d4acbacb4a618582de076dc189ba441b9c19c0515` |
| Canário | `c78790ce03aa9cce0e1db91ab227ec33c9001f07bede7abb2d233702c3b034a6` |

Para exportar o avaliador nativo, usar `study_oracles.prepare` com a família Docker no checkout desta revisão. Fixar modelo, endpoint, imagem e fontes pelo hash. Relaxar apenas a condição literal ` or name in names` na cópia gerada de `transfer.py` e `canary.py`. Congelar os SHA-256 dos dois executáveis exportados antes de gerar a candidata e conferir as mesmas cópias antes de cada execução. Os arquivos de origem fixados são `study_oracle_zip.py` (`20ae4131cfdffffb373974d4daa1e4d3824f4d8d6c8779e4cbfe6c470fe57b01`), `study_docker_artifacts.py` (`c1bbb4f908d56d8688b181d5e325b5535896e838432c77c19c721eeead2f5698`) e `study_docker_runner.py` (`781397f1087fdd73b7be9690b4b34f620aad565d13f916b3e6b0322003fa9446`). Passar ao avaliador só o identificador e os membros do caso. Os resultados reservados ficam no verificador e a ferramenta do modelo vê somente o ZIP e o enunciado histórico.

## Ordem, critérios e orçamento

1. Conferir o digest local de `qwen3.5:4b` (`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`) e a imagem Docker (`sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`). Gerar uma candidata pelo caminho de estudo nativo, usando somente a fonte fixada e a descrição da tarefa. Não gerar outra em caso de erro.
2. Exigir nota 1 na prática. Se passar, executar o controle e a candidata na transferência reservada, nessa ordem, em perfis independentes. Exigir ganho de 0 para 1. Se ambos acertarem, registrar ganho zero e encerrar.
3. Repetir o pareamento no canário em perfis novos com o carregamento nativo dos bytes da skill no braço candidato. Exigir novamente ganho de 0 para 1. Usar `evaluation_only: true`. Nenhuma combinação de notas publica a skill neste ensaio. Uma observação por braço em cada caso permite uma prova preliminar de transferência, sem sustentar uma decisão de promoção.

Limitar a futura execução a cinco avaliações com prazo de até 75 s cada e uma geração com prazo de até 90 s. Incluindo os 90,426 s de diagnóstico já executados, restam 509,574 s do teto de 600 s, dos quais até 465 s podem ser usados pelos seis passos de inferência e até 44,574 s para preparação e verificação. Aplicar o prazo global em conjunto com a limpeza supervisionada do executor. Interromper em erro sem nota, orçamento esgotado, ou insuficiência de tempo para iniciar o próximo passo com limpeza. O modelo usa Ollama local e o terminal fica isolado em Docker sem rede. O custo monetário não é medido pelo recibo local.

A execução reservada continua pendente. Este pré-registro não mede ganho nem ativa a skill.

## Comandos do ensaio

O [runner](../evals/generated_curriculum/run_zip_v9.py) separa a preparação sem modelo, a geração única e a avaliação. A preparação imprime o SHA-256 exigido para as duas fases seguintes. O destino deve ser novo e ficar fora do checkout.

```bash
scripts/nara-python -m evals.generated_curriculum.run_zip_v9 prepare --root "$run"
scripts/nara-python -m evals.generated_curriculum.run_zip_v9 generate --root "$run" --frozen-sha256 "$digest"
scripts/nara-python -m evals.generated_curriculum.run_zip_v9 evaluate --root "$run" --frozen-sha256 "$digest"
```

A execução carrega a skill apenas na variante candidata em um perfil descartável do canário, por meio do avaliador nativo. A lista de observações fica em `result.json` e a geração fica em `generation.stdout`.
