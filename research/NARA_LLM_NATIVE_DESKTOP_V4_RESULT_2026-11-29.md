# Resultado negativo do gate de seleção semântica v4

O pré-teste determinístico com duas janelas próprias passou. Na primeira
invocação do gate v4, as janelas foram lançadas, mas o `computer_use`
temporariamente não as listou; a execução terminou antes do modelo. Após uma
checagem de visibilidade sem LLM confirmar ambas as janelas, o gate usou um
novo diretório para sua **única inferência** Qwen 4B, sem alterar código,
prompt, modelo, deadline ou critérios.

O modelo respondeu somente `19706`, o ID correto do Report observado no
ensaio. O protocolo exigia o objeto JSON `{"window_id":19706}`. O parser
rejeitou a resposta antes de qualquer ação, portanto não houve digitação nem
clique. Os dois markers ficaram ausentes, ambas as fixtures encerraram, a
Mission terminou `failed`, ambos Receipts registraram falha sem efeito e a
Verification ficou `fail`. A resposta bruta e hashes estão em
`research/evidence/NARA_LLM_NATIVE_DESKTOP_V4_2026-11-29.json`.

O acerto semântico do ID sugere que o modelo distinguiu Report de Draft, mas o
gate **não demonstrou execução via LLM**. O v3 permanece negativo, e nenhum
resultado foi regraduado. Testes focados 5/5 e checks 16/16 passaram antes da
inferência.
