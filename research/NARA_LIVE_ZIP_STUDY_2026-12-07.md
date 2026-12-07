# Estudo ZIP local de 07/12: dois pilotos sem promoção

Executei `evals/generated_curriculum/run_zip_study.py` em dois perfis descartáveis,
primeiro com `qwen3.5:4b` e depois com `glm-5.4:cloud` pelo Ollama local.
Os dois usaram a documentação oficial de `zipfile` obtida pela pesquisa e
terminaram com `worker_exit=0`, mas o estudo não atingiu o critério de admissão.
Nenhuma skill foi ativada ou permaneceu no perfil temporário. Os artefatos
completos ficaram nos diretórios temporários abaixo; seus hashes identificam
os resultados sem copiar prompts e respostas para o repositório.

| Modelo | Resultado observado | Recibo SHA-256 |
|---|---|---|
| `qwen3.5:4b` | Currículo gerado e validado. Primeira candidata: prática `dev_03_size_sum` = 0,0; segunda candidata não completou a prática. Resultado `no_change`; transferência e canário não começaram. | `summary.json` `455e91bc93739cb3f573e58a3ef2118be04f44850ba0f497aa7a51139d594120` |
| `glm-5.4:cloud` | Pesquisa e seleção de fonte concluídas; geração de currículo falhou com `ValueError` genérico. Nenhuma prática, transferência ou canário. | `summary.json` `61d5c660940449bf25332b5e1ee7c86d7f16b3196de9d17fd994109dec59b0cd` |

Perfis/recibos: `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-live-zip-study-uhihtm9s/summary.json`
e `/private/var/folders/c4/sn_zf7557_1gcpsyy2qtvwzr0000gn/T/nara-live-zip-study-blmys6zf/summary.json`.
No primeiro, a validação do currículo ficou em
`sha256:7bad406cfa088d6b22f0f104842b23c821051d73644acc8f3805abb129a6884b`.
No segundo, o recibo de falha ficou em
`sha256:55fe38110956653dd0b88971c2c00565b6cd8a9b3751465e8ec9a6ab3ecd9cec`.

Uma chamada diagnóstica separada com o pedido arquivado da segunda execução
retornou JSON válido para o schema (`finish_reason=stop`, 10.056 tokens no
total). Ela não repete o estado congelado do estudo e não reclassifica a falha;
mostra apenas que a rota cloud conseguiu responder a esse pedido em outra
chamada. O recibo original guardava só `error_type=ValueError`. O código agora
classifica falhas de geração com o mesmo código seguro da seleção de fonte e
expõe o identificador do recibo. Essa correção foi testada com incompatibilidade
de schema e timeout injetados; a causa exata da execução cloud anterior permanece
desconhecida porque o erro original não foi preservado.

Esses pilotos não comprovam ganho de aprendizado, nem justificam repetir o
mesmo painel ou promover uma skill. Próxima medição precisa de hipótese e casos
novos congelados antes da inferência, incluindo baseline, transferência e canário.
