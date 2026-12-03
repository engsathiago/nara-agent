# Verificação de resultado de skill nativa

Uma missão que usa uma skill admitida pode comparar uma entrega com um oráculo
independente **congelado antes da execução**. Este fluxo serve para saídas
determinísticas de até 1 MB. Não avalia qualidade semântica nem atribui uma
falha à skill apenas porque suas instruções foram abertas.

1. Crie outra missão para o resultado esperado. Anexe o arquivo esperado com
   `nara mission artifact-add`, faça `nara mission verify-artifact` com
   verificador diferente do autor, e conclua a missão do oráculo.
2. Crie a missão de execução com `nara mission create OBJETIVO --criterion
   CRITERIO --native-skill-oracle-mission MISSAO_ORACULO
   --native-skill-oracle-artifact ARTEFATO_ESPERADO`. A referência e o hash
   ficam no contrato imutável dessa missão.
3. Inicie a missão. O worker deve carregar a skill ativa por `skill_view` e
   anexar seu resultado com `nara mission artifact-add` usando sua identidade
   de executor. O resultado deve ser registrado **depois** do carregamento.
4. Um verificador diferente do executor chama a ferramenta publicada
   `nara_native_skill_verify` com `mission_id`, `criterion` e
   `observed_artifact_id`. A identidade do verificador vem da sessão do runtime;
   a identidade do executor vem do artefato registrado. Também existe o comando
   de operador `nara mission verify-native-skill MISSAO CRITERIO
   ARTEFATO_OBSERVADO --verifier ID --executor ID`. A Nara relê os dois arquivos, compara os bytes, gera um
   artefato próprio com os hashes e a variante observada, e grava PASS/FAIL.
   Em FAIL, a missão passa para `failed`. Repetir o mesmo comando recupera a
   verificação existente sem duplicar eventos.

Para o caminho **automático**, use também `--native-skill-result-tool NOME` ao
criar a missão. Isso exige um único critério. Depois de `skill_view`, o mesmo
worker executa a ferramenta nomeada: o hook de runtime arquiva os bytes reais
do resultado e confirma o recibo. Na próxima manutenção do gateway, um
verificador determinístico de serviço compara essa única saída com o oráculo;
se falhar, a mesma rodada executa o monitor de regressão. Uma segunda missão
distinta com falha confirmada retira a skill. Sem oráculo, sem resultado dessa
ferramenta, com várias saídas candidatas ou com sessão do executor diferente
da sessão que carregou a skill, o serviço não verifica automaticamente.

O monitor em segundo plano só aceita falhas cuja prova possa ser refeita a
partir desses arquivos e do vínculo com `skill_view`. Duas missões distintas
com falhas válidas podem causar rollback da skill, memória e variante. Sem
oráculo congelado, carregamento inequívoco ou verificador independente, não há
essa decisão. Identidades de CLI são rótulos do operador, não autenticação
criptográfica; não se deve tratar esse contrato como uma prova de causalidade
para saídas abertas ou para ações que não cabem na comparação de bytes.

A ferramenta permite a chamada por um subagente verificador com sessão própria.
O fluxo automático usa um verificador determinístico do gateway, com identidade
distinta da sessão do executor; ele não inicia um subagente LLM. O CLI continua
disponível para resultados já anexados ou missões sem ferramenta de resultado
congelada. Identidades de produtor fornecidas pelo CLI ainda são rótulos do
operador, sem autenticação criptográfica.
