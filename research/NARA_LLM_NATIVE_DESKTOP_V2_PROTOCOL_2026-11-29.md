# Gate v2 pré-registrado: decisão de desktop por modelo local

Este protocolo foi registrado antes de qualquer inferência v2. A única janela
permitida é a fixture AppKit Nara criada para o ensaio. O prompt v2 oferece o
centro do campo em pixels locais e o índice AX do botão calculados pelo gate;
o `AIAgent` escolhe e devolve o plano. O validador v1 continua exigindo
exatamente clique no campo, digitação literal e clique no botão, nessa ordem.
O modelo não recebe ferramentas diretas nem dados de outros aplicativos.

Execução única: `scripts/nara-python -m evals.native_mouse.llm_gate --root
/private/tmp/nara-llm-mouse-v2-qwen4b`, modelo `qwen3.5:4b`, digest
`7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13`,
endpoint `http://127.0.0.1:11434`, deadline externo de 90 s. Não ajustar
prompt, validador, modelo ou prazo após observar resultado; não repetir o
ensaio. O diretório precisa ser novo. Ambiente `NARA_HOME` descartável é criado
pelo gate.

Critério de aprovação: resposta parseável, plano com três ações válidas, ações
executadas pelo `computer_use` de produção, texto confirmado por AX, clique
confirmado pelo arquivo `observed.json` escrito pela fixture, Mission concluída,
Receipt e Verification aprovados. Qualquer falha é negativa, mesmo se o modelo
responder texto plausível. O resultado não implica acesso a aplicativos
pessoais, autonomia ampla ou generalização para outras máquinas.

Arquivos congelados SHA256:

- `llm_gate.py`: `2022b1587925c014a4ae21cfa705fef35ecabb196eea82d5dc130048ad0cad24`
- `run_gate.py`: `bfab4f40d780acfe3592f9880a2eefd6b4a2a1fb23eee184782123f2b123ebef`
- `fixture.m`: `ef5dea852eb5dc270b9011f7b7fe676e9c7c848de807c697209b7a6d5bcbc8d2`
- `test_llm_gate.py`: `c8103858863d5cf2b35cadcfe0bb715e02843a5e0bab69a7a42bbd0bf646f7c7`

Pré-teste: 6/6 testes canônicos, `scripts/check --staged` 16/16.
