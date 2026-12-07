# Entrega incremental local da Nara

## Ambiente de homologação

A instalação local no macOS é o primeiro ambiente de uso real. O gateway é
supervisionado pelo `launchd`; o perfil `homologacao` mantém estado separado do
perfil principal. A VPS é uma etapa posterior e não bloqueia o trabalho local.
O bundle de piloto instalado em `/Applications/Nara Agent 525eba1.app`
corresponde ao commit `525eba1`; o DMG e o ZIP estão em
`apps/desktop/release/`. A prova do pacote e seus limites estão em
`research/NARA_LOCAL_DESKTOP_PILOT_2026-12-07.md`.
Antes de usar uma versão nova, conferir `nara gateway status` e reiniciar o
gateway se o commit do processo diferir do checkout instalado.

## Ciclo curto de entrega

1. Implementar uma fatia que atravesse a superfície usada pelo usuário, o
   runtime da Nara e o estado persistido aplicável.
2. Executar apenas os testes focados no caminho alterado e uma prova de efeito
   independente quando houver arquivo, ação externa, gasto ou promoção.
3. Na PR, executar os testes alterados de Mission Control ou das bancadas de
   aprendizado mais o contrato básico. Alterações fora dessas áreas,
   ou sem teste focado, executam a suíte
   de integração completa. A `main` sempre executa a suíte completa. Não
   repetir localmente essa suíte sem falha concreta.
4. Integrar a PR aprovada, reiniciar o gateway local, conferir o commit ativo e
   fazer um smoke curto no perfil `homologacao`.
5. Registrar no datasheet o que foi observado, a limitação e a próxima lacuna.
   Usar a função no piloto, corrigindo problemas encontrados em ciclos seguintes.

Uma prova anterior continua válida para código não afetado. Repetir um gate
somente quando a mudança atingir seu contrato, dependência, ambiente ou modelo,
ou quando surgir falha no piloto. Uma função pode entrar em homologação antes
de todos os gates globais, mas seu estado (`wired`, `verified`, `operational` ou
`promoted`) continua a refletir a evidência real do contrato de construção.

## Verificações que não são adiadas

- Instalação, importação, comando `nara`, inicialização do gateway e leitura do
  estado persistido no caminho alterado.
- Ação externa ou arquivo: efeito observado por leitor independente e recibo
  que distingue sucesso, falha e resultado desconhecido.
- Atualização de estado ou retomada: idempotência no ponto de queda alterado.
- Aprendizado, roteamento ou modelo: comparação em caso reservado antes de
  promover; resultado inconclusivo mantém a variante inativa.
- Trading com capital real, acesso remoto e políticas próprias: gates específicos
  permanecem necessários antes de habilitar esses modos.

Os demais ensaios exploratórios podem ser agrupados ou deixados para o piloto.
Uma falha observada no uso real vira um caso reproduzível e é corrigida no
próximo incremento. A documentação não transforma código presente em função
entregue nem declara concluídas as fases ainda abertas do datasheet.
