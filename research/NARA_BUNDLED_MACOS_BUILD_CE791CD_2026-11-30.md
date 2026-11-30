# Build macOS bundled com execução delegada no Office

Fonte limpa: `ce791cd0aacf90ec93ebd0ce195ebd01f3595d1a` (PRs #161–164
integrados). `scripts/build-bundle.sh --variant bundled` terminou com exit 0,
e a árvore de origem voltou a ficar limpa depois da restauração dos ícones
temporários. O stamp registra esse commit, `dirty=false`, `source=commit-build`,
payload `bundled` e Python 3.14.9.

| Artefato local | SHA-256 |
| --- | --- |
| `apps/desktop/release/NaraBundled-0.0.0-mac-arm64.dmg` | `f63816b0b9bfd1d63f78bdc29d7f9fbbad4e56d414abae971dd636b0c0a70590` |
| `apps/desktop/release/NaraBundled-0.0.0-mac-arm64.zip` | `a7c0f2a005ccc047d47a26a5326ed1e29f3297244084a6e8d0cb14a2e9cfb29f` |

`hdiutil verify` aprovou o DMG. `zipinfo -t` leu 130.566 entradas,
3.900.797.000 bytes descompactados e 1.338.260.035 bytes comprimidos.
Os caminhos fixos substituem o build anterior `7056d6c`; os hashes acima
identificam este build.

O launcher `agent-payload/bin/nara-ce791cd --version`, com `HOME` e
`NARA_HOME` temporários, retornou exit 0, stderr vazio e
`Nara Agent v0.0.0 · commit-build · ce791cd0aacf`. A execução observada levou
14,32 segundos; não é um benchmark de latência de instalação ou de interface.

O smoke de delegação usou o Python e os módulos do payload, confirmando que
`run_agent.__file__` estava dentro da árvore empacotada. O harness
`evals/scoped_memory_workers/office_presence.py` foi lido do checkout do mesmo
commit, pois `evals/` não é distribuído no aplicativo. A tentativa inicial de
executá-lo como módulo do pacote falhou por essa ausência; nenhum modelo foi
chamado nessa tentativa. O harness externo executou com exit 0 em 11,19 segundos.

Com perfil descartável e memória sintética, o filho `qwen3.5:4b` fez duas
chamadas ao Ollama local e retornou `SYNTHETIC-OFFICE-56`. O replay do mesmo
envelope reutilizou o resultado. A API autenticada do Office mostrou uma única
task `done` e uma única lease `released` com a mesma identidade de worker.
A missão continuou `running`, sem verificações; o custo permaneceu desconhecido
e `answer_verified` falso. O recibo é
[nara_bundled_ce791_runtime.json](evidence/nara_bundled_ce791_runtime.json).

Esta rodada cobre o CLI, o runtime de delegação e a API do Office do pacote.
Não abriu a interface gráfica deste novo build, não montou o DMG para instalar,
não testou microfone/wake word nem mediu ganho de aprendizado ou autonomia
geral de desktop. O pacote não tem assinatura Developer ID nem notarização.
O executor ZIP/Docker em desenvolvimento posterior não faz parte deste commit.
VPS permanece em etapa separada.
