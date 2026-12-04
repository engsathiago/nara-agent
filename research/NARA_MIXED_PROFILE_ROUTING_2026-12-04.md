# Roteamento de perfis mistos — 04/12/2026

O roteamento de delegação podia falhar ao calcular o perfil efetivo do primeiro
modelo incompatível, antes de examinar outro candidato válido. A correção filtra
candidatos com toolsets disjuntos antes de classificá-los, tanto na rota
ordinária congelada quanto no provider de delegação. Para uma rota compatível,
mantém a interseção de ferramentas e o menor teto de iterações. Se todas as
rotas forem disjuntas, a delegação recusa; política malformada continua erro.

Os novos casos falharam três vezes na base e passaram depois da correção.
Passaram 71 testes focados, o pre-commit e as 16 verificações de
`scripts/check --commit HEAD`. Não houve inferência. O teste prova seleção de
perfil disponível, não melhora de qualidade de uma equipe real nem custo sob
orçamento agregado equivalente; esses gates permanecem abertos.
