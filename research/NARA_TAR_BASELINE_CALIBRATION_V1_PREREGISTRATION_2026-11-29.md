# TAR v1: triagem de dificuldade registrada antes da inferência

Objetivo: verificar se `ollama-cloud/glm-5.3`, em **uma única chamada sem
ferramentas por caso**, gera um script Python geral capaz de ler `source.tar`
e produzir `manifest.json`. Esta é uma triagem de geração de script. Ela não
mede o agente Nara usando terminal, ferramentas e múltiplos turnos, e não
prova que o baseline end-to-end falha ou que a Nara aprende.

Quatro casos são somente de **desenvolvimento**: symlinks, caminho longo
Unicode em PAX, diretórios explícitos/implícitos e bytes UTF-8. Não há
transferência, holdout, canário, promoção nem skill nesta etapa. Esses casos
nunca serão reaproveitados como transferência ou canário.

## Entradas congeladas

- `development_v1.json` SHA-256
  `3adbb88ba09da770c362f10d370806137855983d0650df859f573e940dbd2510`.
- `run_development.py` SHA-256
  `fad0d8ed77e09ff1ae6e5508015daeb27af590cce390dcbe3ef843497e11d0e9`.
- Testes do avaliador SHA-256
  `967e60e8501cbf9e9afca9acedc808993f199f0810311fdc73f8334b87cdfc3b`.
- SHA-256 dos prompts por caso, na ordem de execução:
  - symlinks `c14ece3ecbfbf186368cb3f81c917a8437daea807df61b3c5003487b4a9d5d7f`;
  - PAX `f97c9daac4548f52855972273dd3a7c976d1d53aed4a7115c9fd3dee9f4e34b1`;
  - diretórios `6adee839f66d979b5403a3213684107f3655fb9f720510b8a3da3d71202bd755`;
  - bytes `8c8a840616ad6bc9e2d2d8022eb723cfd03d44e37b06246e7a2cb409abefecb6`.

O oráculo usa `tarfile` para criar cada arquivo PAX e ler a verdade de
`TarInfo`: `files` é uma lista ordenada de objetos `name,size` somente para
arquivos regulares; `directory_count` conta entradas explícitas; `symlinks`
lista `name,target` sem seguir links; `total_file_bytes` soma `TarInfo.size`
dos regulares. São exigidas exatamente essas quatro chaves.

## Limites e decisão

Um AIAgent isolado por caso, `max_iterations=1`, sem ferramentas,
`api_max_retries=1`, `auto_recovery_cycles=0`, `max_tokens=1600`, orçamento
interno de 75 segundos. Até quatro chamadas cloud no total, prazo externo
de 480 segundos, sem repetição de prompt. O código produzido é executado
duas vezes **localmente**, em perfis novos, sem credencial, com 8 segundos
por execução. Só se classifica uma falha de tarefa reproduzível quando o
mesmo script aceito sai com código 0, produz JSON válido e incorreto nas
duas execuções, com o mesmo resultado. Sintaxe inválida, imports fora do
contrato, ausência de saída, timeout, erro de execução ou mais de uma
chamada cloud são falhas de contrato/execução, separadas.

O custo em USD não tem teto verificável nesta rota; reportar
`cost_status=unknown` quando necessário. A chave já autorizada será lida da
Athena somente para a variável de ambiente do processo e passada ao
AIAgent em memória. Nenhum valor de chave entra em configuração, código,
prompt, stdout ou recibo; os arquivos gerados serão varridos após o ensaio.

Se houver pelo menos uma falha de tarefa reproduzível, propor somente um
**novo** painel de desenvolvimento end-to-end com Nara+terminal, mesmo
modelo e orçamento por variante, para confirmar dificuldade real. Só após
isso se pode congelar holdout e canário inéditos para estudo de melhoria.
Se todos os casos passarem, relatar efeito teto e redesenhar a tarefa antes
de qualquer estudo. Não alterar casos, prompt, avaliador ou critério depois
deste commit.
