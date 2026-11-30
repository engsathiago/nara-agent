# Prova isolada: Nara AIAgent usando Ollama Cloud da Athena

Em 29/11/2026, a Athena instalada (`v0.5.0`) tinha uma credencial Ollama Cloud
ativa. Um launcher temporário, fora do repositório, leu `OLLAMA_API_KEY` do
arquivo de ambiente da Athena **somente em memória** e passou a chave ao
`AIAgent` da Nara. O processo usou `NARA_HOME` temporário, desativou contexto,
memória, revisão em segundo plano e trajetórias, limitou a uma iteração e
enviou apenas duas janelas fictícias como texto. O diretório temporário foi
removido ao sair. Nenhuma credencial, configuração de conta ou dado pessoal
foi escrito no repositório ou enviado ao modelo no prompt.

O inventário da Athena anunciava `qwen3.5:397b`, mas uma chamada direta da
Nara com esse nome recebeu HTTP 410: o endpoint informou que o modelo estava
aposentado. A Athena, quando recebeu `-m qwen3.5:397b` no one-shot, devolveu
o JSON solicitado, mas seu `--usage-file` registrou o **modelo efetivo
`glm-5.3`**, provider `ollama-cloud`, uma chamada, custo `unknown`. Logo,
aquele sucesso não prova capacidade do Qwen 397B; houve fallback.

Uma segunda chamada pelo `AIAgent` da Nara solicitou
`glm-5.3-flash:cloud` diretamente, em perfil temporário sem fallback
configurado. Ela concluiu em uma chamada e devolveu exatamente
`{"window_id": 202}` para a janela fictícia Report (Draft era 101). O status
de custo foi `unknown`; o valor numérico zero não representa serviço grátis.
Essa é uma prova de conexão e formato em texto sintético. Não executou mouse,
teclado, aplicativo, estudo ZIP nem comparação reservada, portanto não promove
os gates de desktop ou aprendizado.

Para um gate futuro, congelar modelo ativo, digest ou versão do serviço quando
disponível, prompt, janela, prazo e critério antes da inferência. O avaliador
deve registrar modelo solicitado e efetivo, `api_calls`, status de custo,
resposta bruta em hash e ação/recibo independentes. A credencial deve ser
fornecida ao processo por fonte local autorizada, sem cópia para config,
artefato ou log. Se o provider não puder comprovar modelo efetivo ou custo,
esses campos permanecem desconhecidos.
