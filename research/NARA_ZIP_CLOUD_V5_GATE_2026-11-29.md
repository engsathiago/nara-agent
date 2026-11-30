# ZIP v5 cloud: falha antes da prática

O painel e runner foram pré-registrados no commit
`dff2c9bdab1ba36b782ab28fe0d7918ddab8e000`, antes da primeira chamada
de modelo para v5. O bloqueio automático anterior impediu execução e não
produziu inferência. Após autorização explícita do proprietário para a Nara
usar a credencial Ollama Cloud existente da Athena em testes isolados, houve
**uma** tentativa completa do runner congelado. A chave passou apenas pela
memória e variável de ambiente do processo; uma verificação posterior não a
encontrou no `config.yaml`, resumo, stdout, stderr ou logs do perfil.

Modelo solicitado: `glm-5.3-flash:cloud`, provider `ollama-cloud`; a API não
ofereceu digest imutável dos pesos. O perfil foi descartável. A pesquisa
coletou três páginas públicas da documentação Python e iniciou a seleção
estruturada de fontes. O log atribuiu a rota `nara_source_selection` ao
modelo/provedor esperados. Essa geração falhou com `ValueError`, registrado no
artefato `sha256:f1112b5d2dd3cd1d2664195cf31b9169322fd3f05e3dd5979585bf69132387b1`.
O recibo dessa etapa preserva apenas a classe da exceção, por isso a causa
precisa não pode ser atribuída ao modelo ou ao adapter sem uma nova prova.

O processo `study-work` saiu 0, mas o **job terminou `failed`**. O runner
também saiu 0 por apenas imprimir o resumo; isso não equivale a sucesso do
estudo e deve ser corrigido em uma mudança posterior ao protocolo congelado.
Não houve candidata, prática, transferência ou canário, e nenhuma skill foi
ativada. O ZIP v5 não prova aprendizado ou ganho. Recibo resumido em
`research/evidence/NARA_ZIP_CLOUD_V5_2026-11-29.json`.

O painel tinha 6 testes focados verdes, check 16/16, e ausência de credencial
na configuração/recibos verificada após a execução. Não repetimos o v5 nem
alteramos casos, prompt, modelo ou critérios após ver o resultado.
