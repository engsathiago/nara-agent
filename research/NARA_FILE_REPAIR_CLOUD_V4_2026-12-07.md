# Transferência diagnóstica de arquivo v4 — 07/12/2026

O plano `evals/file_repair_transfer/holdout_v4.json` foi congelado no commit
`80917bd403` antes da inferência, com SHA-256
`feedff4678c7f65d9f1c21b638d22e73f24051b24a8d9b10d2ee089942e78948`.
Ele pede um arquivo UTF-8 dentro de uma pasta nova, com espaços duplos e
quebra final. Baseline e variante com o procedimento textual extraído de uma
missão real usaram o mesmo `glm-5.4:cloud`, digest
`8699a08638363e6ce6ae766555182554acf963e1c14540118aecaf0f191b04a6`,
as mesmas ferramentas `file,terminal`, seis turnos e o mesmo limite de tempo.
O teste usou perfil e pastas descartáveis; não publicou a skill.

A primeira tentativa não chamou o modelo: o runner tentou preparar as
dependências dentro do perfil descartável e ambos os subprocessos saíram antes
da importação de `ruamel.yaml`. As duas variantes ficaram `unscored`; o plano
não foi alterado. O runner passou a reutilizar o interpretador já preparado,
no commit `b7aaf480a2`, e o plano foi repetido sem mudar o caso.

| Variante | Processo | Arquivo exato | Nota |
| --- | --- | --- | --- |
| Sem procedimento | concluiu | 29 bytes, SHA-256 esperado | 1 |
| Com procedimento textual | concluiu | 29 bytes, SHA-256 esperado | 1 |

Os dois arquivos foram lidos e conferidos por SHA-256 fora da Nara. A diferença
é **zero**. Isso mostra que a bancada agora chega ao modelo e pontua duas
execuções completas; não demonstra aprendizado, vantagem do procedimento ou
qualidade geral do modelo. O procedimento textual não equivale a admissão de
skill nativa. O caso já foi revelado e não será reutilizado para promoção.

[`manifest.json`](evidence/file_repair_cloud_v4_2026-12-07/manifest.json)
liga o plano, os resultados e os oito arquivos de evidência por hash.
[`preflight_failure.json`](evidence/file_repair_cloud_v4_2026-12-07/preflight_failure.json)
guarda a tentativa sem inferência;
[`result.json`](evidence/file_repair_cloud_v4_2026-12-07/result.json) e
[`raw_runs.zip`](evidence/file_repair_cloud_v4_2026-12-07/raw_runs.zip)
guardam as duas execuções pontuadas.
