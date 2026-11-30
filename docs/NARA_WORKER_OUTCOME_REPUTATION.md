# Avaliação das entregas e escolha de workers

Este caminho liga uma tarefa delegada comum à avaliação independente de sua
entrega. A avaliação fornece evidência para escolhas futuras. Não altera pesos
do LLM e não demonstra, por si só, aprendizado generalizável ou superioridade
de um modelo.

## Contrato de funcionamento

1. O operador configura um avaliador por categoria de tarefa no backend
   `nara-measured`. O código do avaliador é confiado pelo operador.
2. Antes de executar o filho, a Nara congela o critério, o código do avaliador,
   os dados privados de avaliação quando presentes e a preparação da tarefa.
3. O runtime observa a execução efetiva. A identidade do envelope e do worker
   liga essa observação à preparação. Uma recomendação de modelo não substitui
   evidência da rota que executou as chamadas.
4. O plugin arquiva o resultado observado e executa o avaliador em processo
   separado. O avaliador recebe a entrega e as evidências disponíveis; o filho
   não recebe o oráculo nem o código privado da avaliação.
5. Somente evidência íntegra e compatível pode influenciar uma escolha futura.
   O worker e a missão atuais conservam sua configuração e seus critérios.

Término da execução, resposta presente, hash válido e nota declarada pelo
próprio worker não constituem aprovação. Uma tarefa sem avaliador configurado
permanece sem avaliação de qualidade por este mecanismo.

## Configuração

O bloco fica em `delegation.backends.nara-measured` do perfil:

```yaml
outcome_evaluators:
  dados.soma:
    version: 1
    evaluator_path: /caminho/avaliar_soma.py
    sha256: HASH_SHA256_DOS_BYTES_DO_AVALIADOR
    criterion: O total corresponde aos dados de entrada e ao formato pedido
    pass_score: 1.0
    timeout_seconds: 30
    # oracle_path: /caminho/dados_privados_de_avaliacao.json
```

O hash é do arquivo real; o valor acima é um marcador que precisa ser
substituído. A categoria é fornecida como `task_category` na delegação nativa.
A missão deve estar vinculada à sessão principal. O mecanismo não cria uma
missão fictícia para atribuir reputação a uma chamada sem vínculo.

Para inspecionar os registros e as estatísticas da categoria:

```sh
nara mission worker-performance --category dados.soma
```

O avaliador usa o protocolo existente de `ProcessEvaluator`: lê um objeto JSON
em stdin e emite um único objeto com `score` entre 0 e 1 e `artifact_paths`,
uma lista de caminhos relativos dos arquivos que produziu como evidência.
O processo tem diretório temporário e ambiente reduzido. Isso não é isolamento
completo do sistema de arquivos; o script é código local confiado.

## Interpretação dos resultados

As estatísticas de entregas comuns são observacionais. Tarefas de uma mesma
categoria podem ter dificuldades diferentes; suas notas não são um benchmark
controlado. O histórico de benchmarks mantém seu protocolo e seus grupos de
comparação próprios.

O incremento inicial escolhia o modelo dentro do especialista já selecionado.
A seleção conjunta agora também compara especialistas relevantes quando o host
fornece capacidades conhecidas: veja `NARA_JOINT_SPECIALIST_SELECTION.md`.
Ela não percorre todo o catálogo sem critério, não descobre uma categoria
desconhecida, não inventa um oráculo confiável e não agenda automaticamente
comparações entre modelos. Esses pontos continuam requisitos distintos do projeto.

O avaliador que expira, falha ou devolve evidência inválida não produz uma
nota inventada. Uma entrega objetivamente errada e uma avaliação que não
conseguiu terminar são estados diferentes. Custo ausente continua desconhecido.
O campo `success_rate` é a proporção aprovada entre as entregas que receberam
nota verificável. Não é a taxa global de sucesso de todas as tarefas: casos
sem avaliação conclusiva ficam nos registros e não entram nessa média.

Uma nota aprovada do worker não conclui automaticamente a missão. Os critérios
e as verificações da missão continuam sob sua autoridade existente.

Reapresentar a mesma observação não deve executar novamente o avaliador nem
contabilizar outra amostra. Essa idempotência diz respeito à avaliação; não
acrescenta um journal de execução aos workers convencionais.

Mudanças de critério, especialista, configuração ou código invalidam a
comparabilidade usada neste caminho. Versões de serviços remotos, pesos
alterados sob o mesmo nome de modelo e componentes externos não são
automaticamente atestados apenas por um hash do código da Nara.

O ambiente do agente principal também participa dessa separação antes da
escolha: ferramentas e seus schemas, instruções estáveis, contexto inicial
herdado e contexto de construção do filho. O host fornece hashes e, no contrato
v2, um inventário de capacidades ligado a esses hashes; o modelo não declara
esse ambiente. IDs de sessão e chamada não definem equivalência.
Se o ambiente necessário não for conhecido, a entrega ainda pode ser
registrada, mas seu histórico não recebe vantagem no roteamento.

A observação das chamadas se refere às tentativas do loop principal da Nara.
Identificadores de modelo devolvidos pelo servidor são evidência declarada pelo
servidor, não uma atestação independente de seus pesos. Retentativas internas
do SDK e chamadas auxiliares não devem ser interpretadas como completamente
cobertas por esse registro.

## Validação

O relatório de implementação registra os ensaios realizados, a evidência
canônica e as limitações observadas. Um ensaio com respostas HTTP controladas
pode provar o circuito de execução e roteamento; não prova ganho de qualidade
de um LLM real.
