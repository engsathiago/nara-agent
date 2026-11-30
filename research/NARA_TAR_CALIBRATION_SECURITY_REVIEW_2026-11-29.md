# Revisão local do harness TAR v1/v2

O harness histórico recebia Python gerado pelo modelo e o executava com
`python -I` em um subprocesso do mesmo usuário. `-I` altera o caminho de
importação e ignora opções de ambiente do Python; não restringe leitura de
arquivos, rede ou processos. Trocar `HOME`, remover a chave do ambiente e
limitar o tempo também não isola o filesystem. O filtro AST recusava alguns
imports e chamadas pelo nome, mas módulos permitidos e objetos de Python
continuavam oferecendo acesso indireto a capacidades do processo. Portanto
o filtro não era um sandbox, e executar uma resposta adversária poderia ler
arquivos acessíveis ao usuário ou ter outros efeitos no host.

## Menor correção aplicada

Os scripts de execução e testes históricos foram retirados dos caminhos
importáveis/executáveis de `evals/` e `tests/`. Cópias **exatas** ficam como
texto estático em `research/evidence/tar_calibration_static/`, com SHA-256
iguais aos protocolos congelados:

| Arquivo estático | SHA-256 |
| --- | --- |
| `run_development_v1.py.txt` | `fad0d8ed77e09ff1ae6e5508015daeb27af590cce390dcbe3ef843497e11d0e9` |
| `run_development_v2.py.txt` | `8569fcfbb31ce98fc65af587c1ca8c0d2683822fe5dd63a2b222ee664752a329` |
| `test_development_v1.py.txt` | `967e60e8501cbf9e9afca9acedc808993f199f0810311fdc73f8334b87cdfc3b` |
| `test_development_v2.py.txt` | `19c1beb193bae55c472d2671cc5737806d7c0dd484b2352ded2791a67b485cea` |

Os JSON de casos, protocolos e recibos v1/v2 permanecem no repositório. Os
commits congelados e hashes documentam o que foi executado na calibração;
o arquivo estático preserva os bytes para auditoria. Um teste atual verifica
os quatro hashes e a ausência do runner ativo. Nenhum código de resposta do
modelo é executado por esse teste. As respostas completas e os logs dos
ensaios antigos existiram apenas nos perfis temporários, que podem expirar;
os recibos versionados contêm hashes e resultados resumidos, não uma prova
autossuficiente de cada token da resposta.

Os resultados não mudam: v1 inconclusivo por contador de sessão; v2 teve
três scripts corretos e uma falha de formato sem nota. Nenhum deles mostrou
fraqueza TAR semântica ou ganho do agente. A varredura feita após v2
encontrou zero ocorrências da chave em 74 arquivos de perfil/runner.

## Condição para um futuro executor

Antes de voltar a executar Python gerado pelo modelo, criar um executor em
isolamento real: conta/namespace ou VM descartável sem montagem do diretório
do usuário, sem credenciais e sem rede, com entrada TAR somente leitura,
diretório de saída restrito, limite de CPU/memória/processos/tempo e coleta
de artefatos pelo host após encerrar o sandbox. O avaliador de confiança deve
comparar o JSON fora desse ambiente. Um filtro AST pode complementar esse
isolamento, mas não substituí-lo. Esta revisão não implementa tal executor e
não autoriza novo ensaio TAR.
