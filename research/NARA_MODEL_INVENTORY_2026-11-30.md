# Inventário de modelos conectado à delegação

O backend `nara-measured` pode consultar o catálogo das rotas configuradas antes
de escolher o modelo de um worker. A observação participa da seleção conjunta
de especialista, modelo e ferramentas, das rotas convencionais e da exploração
controlada. A decisão fica congelada junto da chamada; repetir a chamada usa
esse registro sem consultar novamente o catálogo nem trocar o modelo.

Uma ausência confirmada no catálogo nativo Ollama ou uma conexão recusada
retira a rota das novas escolhas. Falhas ambíguas, formatos não suportados e
catálogos parciais permanecem desconhecidos. Modelos remotos anunciados pelo
Ollama não são apresentados como pesos instalados localmente. Capacidades
observadas são declarações do servidor, não uma medição de qualidade.

## Prova integrada

A revisão `a20cb04c8beaa62ec03b3875eb70f44c1e46948e`, sobre a base
`eaf7ec406d58d5a753496857915e674bd9449538`, passou em **203 testes de treze
arquivos**, sem falhas, e nas **16 verificações locais**. Os dois lotes são
disjuntos: 113 testes de integração/armazenamento e 90 de catálogo/delegação.
Há casos de autenticação, respostas ambíguas, capacidades, seleção nativa,
backend inativo, configuração alterada, replay e preparações concorrentes.

Um teste real no Mac executou `nara mission model-inventory` por meio do módulo
CLI, com perfil e HOME descartáveis, somente duas rotas explícitas e chave
local inerte. O catálogo reconheceu `llama3.2:3b` como listado e instalado,
com suporte declarado a ferramentas; um nome inexistente ficou inelegível.
O comando terminou com código zero. A saída não contém a chave nem o endereço
do endpoint. `execution_verified` permaneceu desconhecido em ambos os casos:
esse teste consultou catálogo/metadados, sem pedir inferência.

A concorrência em banco novo revelou uma disputa na ativação de WAL.
A correção reutiliza as cinco tentativas limitadas do helper SQLite existente;
um lock persistente e erros distintos continuam sendo propagados. As consultas
de rede acontecem fora da transação de escrita. Ao entrar na transação, uma
segunda leitura escolhe o registro vencedor. Duas primeiras preparações podem
consultar o catálogo simultaneamente; replay de um registro persistido não
repete a consulta. O log vermelho original está preservado, sem reescrita.

Scripts, resultados, logs e hashes estão em
[evidence/model-inventory-2026-11-30](evidence/model-inventory-2026-11-30/).

## Ativação e limites

A configuração é opcional e documentada em
[NARA_MODEL_INVENTORY_ROUTING.md](../docs/NARA_MODEL_INVENTORY_ROUTING.md).
Perfis sem essa opção mantêm o comportamento anterior. O perfil pessoal não
foi alterado, e o instalador pessoal não foi reconstruído nesta entrega.

O inventário cobre apenas as rotas explicitamente configuradas, com limite de
32 entradas. Não instala modelos, não procura serviços pelo computador e não
faz polling autônomo. O prazo de dez segundos limita a admissão de novas
consultas, além do timeout de cada consulta; não é um deadline rígido de toda
a operação. Catálogos de providers podem ter cache ou atualização desconhecida.

Esta prova não demonstra disponibilidade de todos os providers, execução de
LLMs, classificação automática de tarefas, ganho de qualidade, identidade
criptográfica dos pesos nem o Agent Profile completo. Esses requisitos seguem
abertos. Não há novo banco de reputação nem migração de configuração obrigatória;
desativar a opção evita novas sondagens, preservando os registros já emitidos.
