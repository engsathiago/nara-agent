# Prazo do avaliador de metas no gateway local — 04/12/2026

Em um ensaio descartável com `qwen3.5:4b`, a missão foi gravada antes da
inferência e a resposta visível terminou em 33,3 s com uma chamada. O
`goal_judge` auxiliar começou depois da entrega, atingiu 60 s sem resposta e
iniciou uma nova tentativa. O recibo de `prompt.submit` permaneceu `started`,
impedindo o segundo pedido do ensaio. Interrompemos deliberadamente a prova
aos 140,28 s. Havia uma missão `running` com quatro eventos e nenhum cartão;
isso não mede o comportamento depois da correção.

No gateway local, só a fase de solicitação ao provider do avaliador agora tem
um orçamento total de 8 s, incluindo descoberta de rota e retries. A decisão
de qualidade só é aplicada depois de uma resposta dentro desse prazo. Se o
prazo expirar, a meta permanece ativa, sem veredito salvo nem continuação
automática. O orçamento de turnos da meta não é consumido nesse caso quando
nenhum gate de qualidade já o havia consumido. Um pedido seguinte pode entrar.
Outras superfícies mantêm o comportamento anterior.

Um teste com gateway real e provedor HTTP loopback reproduziu a fila presa na
base: o segundo pedido não terminava em 16 s. Depois da correção, o primeiro
recibo terminou enquanto o provedor ainda segurava o veredito; o segundo pedido
terminou e seu veredito foi salvo. A resposta antiga, liberada mais tarde, não
alterou o estado. Passaram 55 testes focados e as 16 verificações locais.

Oito segundos fixos podem ser insuficientes para um avaliador local lento.
Nesse caso ele não conclui a meta automaticamente nesse turno. O caminho com
Qwen real após a correção ainda precisa de medição; não foi repetido aqui.
