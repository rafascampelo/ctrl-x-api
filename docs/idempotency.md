# BE-04: idempotência de criação

Os POST de dor, prontuário, adendo, prescrição, conclusão de prescrição,
documento e solicitação de vínculo aceitam `Idempotency-Key` opcional, com
8–128 caracteres ASCII alfanuméricos, `_` ou `-`. O frontend deve gerar UUID v4
para cada intenção de criação, reutilizar **a mesma chave e o mesmo corpo** em
retries, e criar outra chave para um novo evento, mesmo que o conteúdo seja igual.

A identidade do usuário e a operação (incluindo IDs da rota) compõem o escopo.
O servidor compara um hash do payload normalizado; para documentos inclui
título, paciente, nome, MIME e SHA-256 dos bytes. Retry compatível retorna o
mesmo status 201 e a resposta original. Chave com payload diferente retorna 409;
formato inválido retorna 422. Sem header, a criação mantém o comportamento
anterior. O header é aceito no preflight CORS e aparece no OpenAPI.

A chave e a resposta são gravadas na mesma transação que o recurso. A chave
é HMAC-SHA256, e a resposta fica cifrada com chave derivada de `SECRET_KEY`,
pois pode conter dados de saúde. Nunca registrar a chave bruta ou a resposta.
Em MySQL, chave primária única, upsert e lock de linha serializam concorrentes.
No upload, o OCR pode ser repetido, mas a reserva ocorre antes de gravar arquivo
e recurso. Falhas antes do commit liberam a reserva; o upload não pode oferecer
atomicidade entre filesystem e MySQL, então a limpeza de órfãos continua
necessária após falhas abruptas do processo.

O registro expira após 24 horas. `python -m scripts.purge_idempotency` remove
registros vencidos; agendar em ambiente operacional somente após revisão da
janela de retries. A rotação de `SECRET_KEY` invalida a leitura dos snapshots
antigos, exigindo plano de rotação. Não usar chave antiga para novo evento.

Criações de conta/login e transições de estado não integram este contrato;
registro possui unicidade própria e as transições têm regras de estado. O
frontend não deve repetir automaticamente POST sem chave após timeout.
