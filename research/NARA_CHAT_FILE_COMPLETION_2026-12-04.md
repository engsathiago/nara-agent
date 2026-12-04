# Conclusão verificada de arquivo em missão do chat — 04/12/2026

O primeiro caminho de conclusão automática aceita uma missão criada no chat
com um único cartão e um critério literal fornecido pelo usuário: o arquivo
absoluto indicado deve ter um SHA-256 especificado. O verificador usa o recibo
de `write_file` do cartão canônico, abre o destino sem seguir links simbólicos
em qualquer componente, compara os bytes e registra a observação em um
artefato JSON endereçado por conteúdo. A verificação independente permite a
transição `running` → `verifying` → `completed` no mesmo ID de missão.

O teste `tests/plugins/mission_control/test_chat_kanban_worker_receipt.py`
atravessa chat em português com modelo HTTP roteirizado, gateway/dispatcher e
worker real em subprocesso. Na base anterior o cartão terminava e o recibo era
confirmado, mas a missão ficava `running` sem verificação. Depois da mudança,
o cenário positivo fechou. Os cenários de arquivo ausente, conteúdo diferente,
substituição por symlink e critério em texto livre mantiveram a missão aberta.
Falha de armazenamento e duas varreduras concorrentes não duplicaram a prova
ou a conclusão. Seis cenários e as 16 verificações de `scripts/check --commit
HEAD` passaram no commit de implementação.

O artefato registra caminho, hash e IDs de missão/cartão/recibo; os bytes do
arquivo permanecem no destino. O teste não mede escolha da ferramenta por LLM
real, conclusão de vários cartões, critérios livres nem síntese aberta do LLM.
