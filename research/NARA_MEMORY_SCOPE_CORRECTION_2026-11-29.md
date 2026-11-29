# Correção de memória com escopo de projeto — 29/11/2026

Em `main` e752e0972d, a ferramenta `nara_memory_correct` passava a camada do fato original, mas omitia seu escopo ao gravar a candidata. Para um fato `project:nara` já presente na memória temporal, a regressão retornou `a correction must keep the same layer and scope`. O teste primeiro falhou com esse erro.

A chamada agora usa o escopo do original. No perfil temporário, a candidata ficou em `candidate`, apontou para o ID original e só substituiu o fato atual após `promote`; o texto original continuou disponível no histórico. `scripts/run_tests.sh` passou nos três arquivos de memória temporal, descoberta e Memory Gateway: 13/13 testes. `scripts/check --staged` passou nos 16 checks.

O gate verifica o contrato local da ferramenta para uma memória compartilhada de projeto. Não mede a veracidade da correção proposta por um modelo nem prova sincronização entre clientes externos reais.
