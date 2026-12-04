# Orientação de delegação da Nara — 04/12/2026

O hook `pre_llm_call` do Mission Control agora apresenta o melhor especialista
como `catalog_match`. Esse sinal registra a relevância no catálogo e mantém o
identificador da resolução. Ele aparece quando há candidatos e orienta a líder
a escolher o menor arranjo suficiente para a tarefa.

- Execução direta é o padrão.
- Um especialista deve oferecer uma competência concreta que melhore ou viabilize a entrega.
- Uma equipe exige saídas verificáveis, entregas independentes ou transferências explícitas entre workers e benefício concreto frente à líder ou a um único worker, considerando coordenação, custo e síntese.

O hook orienta o modelo antes de ele decidir se chama `delegate_task`. A escolha
segue com a líder e respeita pedidos explícitos de delegação. O teste de integração
verifica essa orientação na requisição HTTP da líder com um transporte controlado,
sem carregar instruções privadas de especialistas. O teste mede a entrega da
orientação ao modelo. O efeito sobre decisões de um LLM real continua em aberto.

Nos dois casos de 03/12, a equipe empatou a qualidade e usou mais tempo e tokens.
No painel Qwen 27B de 04/12, ela melhorou a qualidade da reposição em um caso e
manteve a da cotação, com aumento de tempo e tokens em ambos. A promoção de
delegação automática exige resultados comparáveis em tarefas reservadas e controle
de orçamento. [Painel de 03/12](NARA_DYNAMIC_TEAM_STRUCTURED_V3_2026-12-03.md),
[painel Qwen 27B de 04/12](NARA_TEAM_QWEN27_BOUNDED_2026-12-04.md).
