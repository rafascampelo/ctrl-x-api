# Idempotência para POSTs de recursos

Todos os POSTs de recursos e transições aceitam `Idempotency-Key` opcional,
com 8–128 caracteres ASCII alfanuméricos, `_` ou `-`. Cadastro, login,
renovação e logout são operações de autenticação e ficam fora deste contrato.
O frontend deve gerar UUID v4 por intenção, reutilizar a mesma chave e corpo
em retries, e criar outra chave para uma nova intenção.

A conta autenticada e a operação (incluindo IDs da rota) definem o escopo. O
servidor compara um hash do payload normalizado; uploads incluem campos, nome,
MIME e SHA-256 dos bytes, sem depender do boundary multipart. Retry compatível
reproduz a resposta original; reutilizar a chave com payload diferente retorna
409; chave inválida retorna 422. Sem header, o comportamento existente é mantido.

Autorização é verificada antes de reproduzir uma resposta. Em particular, uma
relação profissional-paciente revogada impede novos retries de prontuários e
documentos protegidos. No MySQL, upsert e lock da linha serializam requests
concorrentes; a reserva, alteração de domínio e resposta cifrada são confirmadas
na mesma transação. Respostas que podem conter dados de saúde são cifradas com
chave derivada de `SECRET_KEY`; chaves brutas e conteúdo clínico não são
registrados em logs.

O registro expira após 24 horas. `python -m scripts.purge_idempotency` remove
registros vencidos; agendar em ambiente operacional somente após revisar a
janela de retries. Rotacionar `SECRET_KEY` invalida snapshots existentes e
requer um plano de rotação. Uploads não têm atomicidade entre filesystem e
MySQL; limpeza de arquivos órfãos ainda é necessária após falhas abruptas.
