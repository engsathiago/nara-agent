# Admissão de gravações locais de uma missão

O runtime usa o recibo recuperável de `write_file` para autorizar uma
sobrescrita local de uma tarefa vinculada. A verificação do estado e o
registro da intenção ocorrem na mesma transação SQLite das mudanças de
estado e recibos da missão. Se o cancelamento ou um recibo pendente ou
incerto já estiver registrado, a chamada recebe um erro de preparação.
Repetir uma chamada que já possui recibo também resulta em bloqueio e
preserva o recibo original para conciliação.

Quando a intenção vence a corrida, a gravação já admitida pode chegar ao
destino depois de um cancelamento. Após falha entre a preparação e a coleta
do resultado, a conciliação consulta o arquivo e seu SHA-256. O caso sem
evidência suficiente continua a exigir uma decisão independente.

A proteção cobre sobrescritas locais observáveis executadas pelo hook em
tarefas já vinculadas. O lançamento e a ativação do worker, a cobrança e
reserva de orçamento, os demais tipos de efeito, os agendadores externos e
a indisponibilidade do vínculo de missão exigem mecanismos próprios.

O teste local pausa uma chamada após a leitura inicial da missão, grava o
cancelamento ou a intenção concorrente por outra conexão e libera a chamada
pausada. Um novo processo passa novamente pela preparação e pelo despacho
do runtime. O destino permanece sem gravação e a reconstrução do histórico
preserva o estado e os recibos esperados.
