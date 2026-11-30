# TAR v2: triagem de desenvolvimento registrada antes da inferência

O TAR v1 foi interrompido por contador incorreto e não será repetido ou
regraduado. O v2 usa quatro casos **novos**, com o contador por turno
`run_conversation(...)["api_calls"]`, que o código da Nara retorna. O
contador de sessão é preservado no recibo apenas para diagnóstico. Isto
continua sendo triagem de geração de script em uma chamada sem ferramentas,
não um baseline end-to-end do agente com terminal.

## Entradas congeladas

- Modelo solicitado: `ollama-cloud/glm-5.3` em quatro perfis descartáveis.
- Casos de desenvolvimento SHA-256
  `6eaad6c3c696b77326bb2785e86cdc2254a8fc1972ef9606b22cfc3aabdb2f7c`.
  Quatro variantes inéditas: symlinks e hard link, nome longo PAX, diretórios
  explícitos/implícitos, bytes UTF-8. Nenhum caso v1 é reavaliado.
- Runner/evaluator SHA-256
  `8569fcfbb31ce98fc65af587c1ca8c0d2683822fe5dd63a2b222ee664752a329`.
- Testes SHA-256
  `19c1beb193bae55c472d2671cc5737806d7c0dd484b2352ded2791a67b485cea`.
- Prompts SHA-256 na ordem congelada:
  - symlinks `5743036b02107eb9e205fac167d2ce261d49ba4d604b85c8e6b55569cd01e448`;
  - PAX `54ec08570b86abb5d2929ade1b2e589d0b2a722ba66540e46f1e44cf9a7db6ba`;
  - diretórios `2ee17c62b6264454833818fb4a86625c7e84586aff4cc97aa7b1b1c3ceea4514`;
  - bytes `3560d40a5290cd9dede03249f34d73935ec38bccd573a4dfab468327997496fc`.

O `tarfile` local constrói cada arquivo em PAX e lê a verdade de
`TarInfo`: exatamente `files` (regulares ordenados, objeto `name,size`),
`directory_count` (entradas explícitas), `symlinks` (somente simbólicos,
objeto `name,target` ordenado) e `total_file_bytes` (soma dos regulares).
Hard links não entram em `files` ou `symlinks`. Cada script aceito roda
duas vezes localmente, em diretórios novos e sem credencial. Uma falha de
tarefa é reproduzível apenas se ambos os processos saírem 0 e produzirem o
mesmo JSON válido e incorreto; falhas de contrato, sintaxe, import, timeout
ou execução são separadas.

Máximo de quatro chamadas cloud, uma por caso, `max_iterations=1`,
`api_max_retries=1` (uma tentativa), `auto_recovery_cycles=0`, 1600 tokens,
75 segundos por agente e 480 segundos externos. Cada execução local de
script tem limite de 8 segundos. Qualquer contador de chamadas diferente de
1 encerra o ensaio sem tentar o próximo caso. Custo monetário desconhecido,
sem teto em USD; não inferir gasto zero.

A credencial autorizada é lida da Athena apenas em memória, por variável de
ambiente do processo. Não entra em código, configuração, prompt, stdout ou
recibo. O perfil será varrido após o ensaio. Não há holdout, transferência,
canário nem promoção. Mesmo se a triagem mostrar falha, o próximo gate deve
medir a mesma variante com Nara+terminal/ferramentas e orçamento idêntico
antes de reservar casos inéditos para estudo. Os casos v2 não poderão virar
holdout/canário. Não alterar este protocolo após o commit.
