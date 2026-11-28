# Contratos implementados para o frontend

Todas as rotas abaixo usam `/api/v1`. JSON, UUIDs e datas ISO 8601 em UTC.
Enviar `credentials: "include"` em fetch e o Origin permitido nas mutações.
As respostas autenticadas possuem `Cache-Control: no-store`.

## Autenticação

**Contrato vigente de renovação:** [BE-03](session-management.md).

| Método e rota | Entrada | Sucesso |
| --- | --- | --- |
| `POST /auth/register` | `email`, `password` (12–128 caracteres), `full_name`, `role`; profissional exige `crefito_region` e `crefito_number` | 201, `{id, email, role}` |
| `POST /auth/login` | `email`, `password` | 200, `{id, email, role}` e cookies `ctrlx_access` e `ctrlx_refresh` |
| `GET /auth/me` | Cookie | 200, `{id, email, role}` |
| `POST /auth/refresh` | Cookie `ctrlx_refresh` e Origin | 204, novos cookies; 401 se expirado/revogado, 409 em renovação concorrente |
| `POST /auth/logout` | Cookie e Origin | 204, revoga sessão e remove cookie |

Cookies HttpOnly, host-only, SameSite=None e Secure fora de desenvolvimento;
development usa SameSite=Lax sem Secure. Access token válido por 900 segundos.
`POST /auth/login`, `GET /auth/me` e `POST /auth/refresh` expõem
`X-Session-Remaining` com os segundos restantes. O refresh rotativo funciona
mesmo após expirar o access token. Seu limite inicial absoluto é de 7 dias e
o limite por inatividade é de 24 horas. Em 401 do refresh, o frontend volta ao
login; em 409, aguarda a outra aba atualizar o cookie. Login limitado a cinco
tentativas por conta em 300 segundos, com 429 e `Retry-After`.

## Perfis e vínculos

| Método e rota | Entrada | Sucesso |
| --- | --- | --- |
| `GET /me` | Cookie | 200, perfil próprio |
| `PATCH /me` | `{full_name}` | 200, perfil atualizado |
| `GET /patients/{patient_id}` | Cookie | 200, perfil do paciente próprio ou vinculado ativamente |
| `GET /patients` | Profissional; `limit` (1–100, padrão 20), `cursor` UUID opcional | 200, `{items, next_cursor}`, somente pacientes com vínculo ativo |
| `GET /me/professional-links` | `limit` (1–100, padrão 20), `cursor` UUID opcional | 200, `{items, next_cursor}` |
| `POST /me/professional-links` | Paciente envia `{professional_id}` | 201, vínculo pendente |
| `POST /me/professional-links/{link_id}/accept` | Profissional destinatário, sem corpo | 200, vínculo ativo |
| `POST /me/professional-links/{link_id}/reject` | Profissional destinatário; pedido pendente, sem corpo | 204, pedido recusado |
| `POST /me/professional-links/{link_id}/revoke` | Um dos participantes, sem corpo | 204, inclusive se já revogado |

Os vínculos retornam `patient: {full_name, email}` e
`professional: {full_name, email}`, preservando `patient_id` e
`professional_id`. Veja [BE-05](connection-details.md) para um exemplo completo.

Perfil tem `{id, user_id, role, full_name}`. `id` identifica o perfil de paciente
ou profissional. `user_id` identifica a conta e corresponde a `id` de `/auth/me`.
Usar o ID de perfil nos parâmetros `patient_id` e `professional_id`.
O profissional também recebe `crefito_region`, `crefito_number`,
`account_status` e `verification_status`. Nome e CREFITO são editáveis.
O paciente não pode enviar campos profissionais. Campos adicionais são rejeitados.

Novo cadastro `PROFESSIONAL` exige regional (inteiro 1–22) e número (string de
1–7 dígitos positivos, sufixo `-F` opcional). `0012345-f` normaliza para `12345-F`;
`-TO` é rejeitado. Isso valida formato, não habilitação. Cadastro de pacientes,
login, cookie e `/auth/me` mantêm seus contratos. Colisão de email ou CREFITO no
cadastro profissional retorna 409 `Unable to register with these details`.

```json
{"email":"synthetic-physio@example.test","password":"fake-password-123","full_name":"Profissional Fictício","role":"PROFESSIONAL","crefito_region":3,"crefito_number":"12345-F"}
```

`PATCH /me` continua exigindo `full_name`. Para completar/alterar CREFITO, envie
regional e número juntos, não nulos. Colisão retorna 409
`Unable to update profile with these details`, sem atualização parcial.
Exemplo de resposta profissional, com identificadores fictícios:

```json
{"id":"00000000-0000-0000-0000-000000000001","user_id":"00000000-0000-0000-0000-000000000002","role":"PROFESSIONAL","full_name":"Profissional Fictício","account_status":"active","crefito_region":3,"crefito_number":"12345-F","verification_status":"unverified"}
```

O CREFITO é declarado pelo profissional e passa por validação de formato.
A conta profissional fica ativa desde o cadastro. O perfil retorna
`account_status: "active"` em `GET /me` e `PATCH /me`.
O aceite exige uma solicitação pendente destinada ao profissional. Leitura
de dados do paciente pelo profissional exige vínculo ativo.
`verification_status` é um campo legado de leitura que a interface pode ignorar.

Vínculo tem `{id, patient_id, professional_id, status, created_at, accepted_at,
revoked_at, closed_at}`. Status `pending`, `active`, `revoked`, `rejected` ou
`cancelled`. Datas de aceite e revogação
são nulas enquanto não ocorrerem. O paciente inicia o pedido, e o profissional
destinatário aceita. Criar pedido requer conhecer o UUID do profissional.
Uma busca pública de profissionais depende de contrato futuro.
Pedidos pendentes não liberam acesso. Existe no máximo um vínculo ativo por
paciente, inclusive sob concorrência. Sem vínculo ativo, pode haver pedidos
pendentes para vários profissionais. Criar pedido com vínculo ativo retorna 409;
o paciente deve encerrá-lo primeiro. Um aceite cancela atomicamente todos os
demais pedidos pendentes. Eles nunca voltam a liberar acesso: é necessário novo
pedido do paciente, inclusive após encerrar o vínculo atual.

`reject` recusa somente pedido pendente; outro estado retorna 409. `revoke`
preserva compatibilidade: em pendentes, cancela se o ator é paciente e recusa se
é o profissional; em ativos, encerra; em estados terminais, retorna 204 idempotente.
`closed_at` marca qualquer encerramento; `revoked_at` marca encerramento de ativo.
As recusas e cancelamentos anteriores à migration permanecem no histórico como
`revoked`, pois não é possível inferir sua intenção retroativamente.

A lista inclui apenas vínculos do usuário autenticado, ordenados por UUID,
com cursor exclusivo. Seguir `next_cursor` até ser nulo. IDs são imutáveis,
e a ordem por UUID não representa ordem cronológica.

## Erros

Formato `{detail: string}`. 401 requer login, 403 indica papel ou Origin
sem permissão, 404 cobre recurso inexistente ou fora do escopo do usuário,
409 indica conflito de estado, 422 indica payload/parâmetro inválido.
Erros de validação omitem os valores recebidos.

## Diário de dor

| Método e rota | Entrada | Sucesso |
| --- | --- | --- |
| `POST /me/pain-entries` | Paciente: `{region, intensity, description?, occurred_at?}` | 201, entrada persistida |
| `GET /me/pain-entries` | Paciente da sessão, com filtros e paginação opcionais | 200, `{items, next_cursor}` |
| `PATCH /pain-entries/{entry_id}` | Paciente dono: subconjunto não vazio dos campos de criação | 200, entrada atualizada |
| `DELETE /pain-entries/{entry_id}` | Paciente dono; sem corpo | 204 |
| `GET /patients/{patient_id}/pain-entries` | Paciente dono ou profissional com vínculo ativo; filtros e paginação opcionais | 200, `{items, next_cursor}` |

Entrada tem `{id, patient_id, region, intensity, description, occurred_at,
created_at, updated_at}`. IDs são UUIDs; `patient_id` vem da sessão na criação,
nunca do corpo enviado. `region` aceita 1–100 caracteres após remover espaços
externos; `intensity` é inteiro de 0 a 10 (booleanos, strings e frações são
rejeitados); `description` é opcional/nula e aceita até 2000 caracteres.
Campos adicionais são rejeitados. No PATCH, somente `description` aceita null;
campos omitidos preservam o valor atual. Exclusão remove a entrada, preservando
seu evento de auditoria, sem guardar o conteúdo clínico no evento.

`occurred_at` representa quando a dor ocorreu. Exige ISO 8601 com timezone;
quando omitido na criação, recebe o instante atual. Datas são normalizadas para
UTC e `occurred_at` tem precisão de segundos (frações são descartadas).
`created_at` e `updated_at` são controlados pelo servidor. Converta datas para o
fuso do paciente na interface.

Lista por `(occurred_at, id)`, em ordem decrescente por padrão. `order=asc` inverte
a ordem; `order=desc` mantém o padrão. O cursor é exclusivo e opaco; `limit` vai
de 1 a 100, padrão 20. Reenvie `next_cursor` como parâmetro URL usando
`URLSearchParams`, preservando filtros e ordem; null encerra a paginação. `start`
inclui o instante inicial; `end` exclui o final. Ambos exigem timezone e, se
enviados juntos, `start < end`. Sem filtros, a consulta inclui todo o histórico,
sempre paginado. Alterações concorrentes de `occurred_at` podem mover entradas
entre páginas; recarregue a lista após editar.

`region` filtra por região exata após remover espaços externos (1–100 caracteres;
a comparação de maiúsculas e acentos segue a collation do banco). `min_intensity`
e `max_intensity` são limites inclusivos entre 0 e 10; juntos exigem mínimo não
maior que máximo. Filtros inválidos retornam 422. As mesmas opções valem para
as duas rotas de leitura. O índice existente
`ix_pain_entries_patient_time_id (patient_id, occurred_at, id)` sustenta o
escopo por paciente, o período e a ordenação paginada. Os filtros de região e
intensidade são aplicados dentro desse escopo; se o volume por paciente crescer
muito, avaliar `EXPLAIN` no MySQL com dados representativos antes de acrescentar
índices.

Exemplo de consulta profissional após aceite do vínculo:

```http
GET /api/v1/patients/11111111-1111-4111-8111-111111111111/pain-entries?region=Joelho%20esquerdo&min_intensity=4&max_intensity=7&start=2026-01-01T00%3A00%3A00Z&end=2026-02-01T00%3A00%3A00Z&order=desc&limit=20
```

```json
{
  "items": [{
    "id": "22222222-2222-4222-8222-222222222222",
    "patient_id": "11111111-1111-4111-8111-111111111111",
    "region": "Joelho esquerdo",
    "intensity": 5,
    "description": "Exemplo fictício",
    "occurred_at": "2026-01-02T15:30:00Z",
    "created_at": "2026-01-02T15:31:00Z",
    "updated_at": "2026-01-02T15:31:00Z"
  }],
  "next_cursor": null
}
```

```json
{"region":"Joelho esquerdo","intensity":5,"description":"Exemplo fictício","occurred_at":"2026-01-02T12:30:00-03:00"}
```

Profissionais nunca criam, editam ou excluem entradas, mesmo com vínculo ativo
(403). Leituras por profissionais exigem vínculo ativo em cada
requisição; pendência/revogação bloqueia acesso (404), sem apagar o diário.
Outro paciente recebe 404 para leitura, edição ou exclusão. Sessão ausente
retorna 401; mutações exigem Origin permitido, inclusive DELETE (CORS habilitado).
Respostas de sucesso usam `Cache-Control: no-store`.

## Linha do tempo, calendário e dashboard do paciente

| Endpoint | Parâmetros | Resposta |
| --- | --- | --- |
| `GET /me/timeline` | `month` (AAAA-MM) ou `date` (AAAA-MM-DD), `timezone` (IANA), `category`, `limit`, `cursor` | `{items, next_cursor}` |
| `GET /me/calendar` | `month` (AAAA-MM), `timezone` (IANA) | `{month, timezone, days, pain}` |

As rotas usam o paciente autenticado. Datas e meses começam à meia-noite
local e terminam antes da meia-noite seguinte ao período solicitado. Quando
omitido, `timezone` usa UTC. O frontend usa o fuso do navegador. Cada evento
de dor usa o UUID, a região, a intensidade e o instante UTC da entrada do
diário. O cursor é opaco e deve ser reenviado com o mesmo filtro. As
categoria `clinical_record` projeta prontuários finalizados pela data de
finalização. O evento inclui região e intensidade quando informada.
A categoria `exercise` projeta conclusões de rotinas prescritas.

O calendário retorna apenas datas com registros, com `date` e
`pain_count`, com `clinical_record_count` nos dias com finalizações e
`exercise_count` nos dias com conclusões de exercícios.
O dashboard usa `pain.count`, `pain.average_intensity` e
`pain.latest_intensity` do mesmo mês. Em meses sem registros, a média e a
última intensidade são nulas. Uma intensidade registrada de zero é válida.

A migration `0007_pain_entries` cria a entidade e um índice por paciente/data/ID,
sem tabelas adicionais de timeline ou calendário. `care_audit_events` registra
`pain_entry_created`, `pain_entries_viewed`, `pain_entry_updated` e
`pain_entry_deleted`, contendo somente ator, paciente, recurso, ação e instante.

## Prontuários digitais

| Endpoint | Permissão | Resposta |
| --- | --- | --- |
| `POST /clinical-records` | Profissional com vínculo ativo, informa `patient_id` e campos clínicos | 201, rascunho |
| `GET /clinical-records` | Paciente da sessão, ou profissional com vínculo ativo e filtro `patient_id` | 200, `{items, next_cursor}` |
| `GET /clinical-records/{record_id}` | Paciente dono ou profissional com vínculo ativo, respeitando a visibilidade do rascunho | 200, prontuário com adendos |
| `PATCH /clinical-records/{record_id}` | Profissional autor com vínculo ativo, envia campos clínicos a atualizar | 200, rascunho atualizado |
| `POST /clinical-records/{record_id}/finalize` | Profissional autor com vínculo ativo | 200, prontuário finalizado |
| `POST /clinical-records/{record_id}/amendments` | Profissional com vínculo ativo, envia `{reason, content}` | 201, adendo |

A listagem aceita `limit` e `cursor`. Os campos clínicos são
`chief_complaint`, `anamnesis`, `physical_assessment`, `body_region`,
`pain_intensity` (opcional, inteiro de 0 a 10), `functional_limitations`,
`therapeutic_goals`, `care_plan` e `notes` (opcional).

Rascunhos ficam visíveis ao autor enquanto houver vínculo ativo. O paciente
mantém acesso aos próprios registros finalizados após a revogação. O
profissional do vínculo atual pode acrescentar um adendo, que tem autoria
própria. O conteúdo finalizado permanece imutável e uma tentativa de
alterá-lo pelo autor retorna 409. A API audita leitura, criação, edição,
finalização e adendos sem guardar conteúdo clínico na auditoria.

## Prescrições de exercícios

| Endpoint | Permissão | Resposta |
| --- | --- | --- |
| `POST /patients/{patient_id}/prescriptions` | Profissional com vínculo ativo | 201, prescrição |
| `GET /patients/{patient_id}/prescriptions` | Profissional com vínculo ativo | 200, `{items, next_cursor}` |
| `GET /me/prescriptions` | Paciente da sessão | 200, `{items, next_cursor}` |
| `POST /me/prescriptions/{prescription_id}/completions` | Paciente dono, envia `{notes?}` | 201, conclusão |

Criação aceita `{title, frequency, clinical_notes?, exercises}`, com um a
50 exercícios no formato `{name, sets, reps, notes?}`. `frequency`
contém a agenda recomendada pelo profissional, em texto. Cada conclusão
registra o momento UTC da requisição. As listagens aceitam `limit` e
`cursor` e incluem exercícios, conclusões e autoria. O paciente mantém
o acesso à prescrição e aos registros após o fim do vínculo. Cada acesso
ou mudança é auditado sem guardar o conteúdo da prescrição na auditoria.

## Documentos privados e OCR

| Endpoint | Entrada | Resposta |
| --- | --- | --- |
| `POST /documents` | Multipart com `title` e `file`, `patient_id` para profissional e `document_kind=exam` para exame | 201, documento com resultado da extração |
| `GET /documents` | `patient_id` para profissional, `limit` e `cursor` opcionais | 200, `{items, next_cursor}` |
| `GET /documents/{document_id}/download` | Sessão com acesso ao documento | 200, anexo original |
| `POST /documents/{document_id}/verify` | Revisão humana do texto OCR: `{extracted_text}` | 200, documento com texto revisado |
| `POST /documents/{document_id}/receipt` | Paciente dono confirma recebimento de documento enviado por profissional; sem corpo | 204 |
| `POST /documents/{document_id}/clinical-validation` | Fisioterapeuta com vínculo ativo e acesso explícito envia `{decision: "validated"}` ou `{decision: "rejected"}` | 200, documento com decisão clínica |
| `GET /documents/{document_id}/events` | Participante com acesso ao documento; `limit` (1–100) e `cursor` opcionais | 200, `{items, next_cursor}` |
| `POST /documents/{document_id}/access/{professional_id}` | Paciente dono concede acesso ao profissional do vínculo ativo | 204 |
| `DELETE /documents/{document_id}/access/{professional_id}` | Paciente dono revoga a permissão do profissional | 204 |

O paciente pode listar, baixar e revisar os documentos da própria conta.
O profissional precisa de vínculo ativo e de permissão para cada documento.
Um envio feito pelo profissional gera permissão para aquele vínculo. Quando
o vínculo termina, as permissões dele deixam de valer. Um novo vínculo exige
novas permissões, inclusive para o mesmo profissional.

A API aceita PDF, JPEG, PNG e WebP de até 10 MiB. Ela verifica extensão,
tipo declarado e assinatura e entrega os arquivos somente como anexos autenticados.
`ocr_status` é `completed`, `failed` ou `unsupported`. Quando alguma página
do PDF não tiver camada de texto, o documento exige transcrição manual. O usuário pode revisar uma
extração ou enviar uma transcrição manual não vazia de até 20.000 caracteres.
`is_verified` registra somente a revisão do texto OCR, nunca a validação clínica.
O original e o resultado inicial da extração são preservados. Os eventos de
auditoria não contêm arquivos nem texto clínico.

### Origem, recebimento e validação clínica (BE-07)

`uploaded_by` é o UUID da conta que enviou o arquivo; `uploaded_by_role` guarda
`PATIENT` ou `PROFESSIONAL` no momento do envio; `patient_id` identifica o dono
do documento. `origin_status` vale `patient_account` ou
`linked_professional_account` conforme a conta autenticada e, no segundo caso,
o vínculo ativo no momento do envio. Isso comprova qual conta fez o upload, não a autenticidade
de um laudo emitido por terceiros. `document_kind=exam` identifica arquivos que
podem receber decisão clínica; o padrão `other` preserva os clientes antigos e
não rotula documentos históricos como exames. Documentos antigos têm o papel do
remetente preenchido pela migration `0013_document_origin_validation`; seu estado
clínico é `not_applicable`, mesmo se o OCR já tiver sido revisado. Um novo exame
começa em `pending`.
O campo de papel permanece temporariamente anulável no banco para que instâncias
antigas possam concluir uploads durante a troca de versão; a nova API resolve
esses casos pela conta autora. Novos uploads já gravam o papel explicitamente.

| Aspecto | Estados e transições | Responsável |
| --- | --- | --- |
| Origem do upload | `uploaded_by_role` é fixado no upload e não muda | Conta autenticada; profissional precisa de vínculo ativo |
| Revisão OCR | `is_verified=false` → `true` após `POST /verify` | Paciente pode revisar seu próprio envio; profissional com acesso pode revisar enquanto não houver decisão clínica final |
| Recebimento | `receipt_status=pending` → `confirmed` para envio profissional; `not_applicable` para envio do paciente | Paciente dono, opcional, via `POST /receipt` |
| Decisão clínica | Para `document_kind=exam`, `clinical_status=pending` → `validated` ou `rejected`, uma única vez; `other` fica `not_applicable` | Fisioterapeuta com vínculo ativo **e permissão individual ao documento** |

Um envio profissional **não** pede revisão OCR ao paciente:
`patient_ocr_review_required=false`, mesmo quando `is_verified=false`. O paciente
continua podendo baixar o original e, se quiser, confirmar recebimento; essa
confirmação não valida origem ou conteúdo clínico. Para envio do paciente,
`patient_ocr_review_required=true` até que alguém autorizado revise/transcreva
o OCR. A decisão clínica nunca é automática pelo papel do remetente nem pela
revisão do OCR. Após decisão clínica, o OCR fica congelado; nova decisão retorna
409 e exige um fluxo futuro de correção formal.

`POST /verify` retorna 403 se o paciente tentar revisar OCR de um envio
profissional. `POST /receipt` retorna 409 para envio do paciente e é idempotente
para envio profissional. A decisão clínica retorna 403 para paciente, 404 sem
vínculo ativo ou sem permissão individual, 409 para `other` ou se já houver decisão e 422 para
`decision` inválida. Revogação do vínculo ou da permissão impede novas ações e
leituras profissionais; o paciente mantém o histórico. Respostas de documentos
usam `Cache-Control: no-store`.

Exemplo de resposta após envio profissional (UUIDs e texto fictícios):

```json
{
  "id": "22222222-2222-4222-8222-222222222222",
  "patient_id": "11111111-1111-4111-8111-111111111111",
  "uploaded_by": "33333333-3333-4333-8333-333333333333",
  "uploaded_by_role": "PROFESSIONAL",
  "origin_status": "linked_professional_account",
  "document_kind": "exam",
  "title": "Exame fictício",
  "file_name": "exame.pdf",
  "content_type": "application/pdf",
  "size_bytes": 1024,
  "ocr_status": "completed",
  "ocr_error": null,
  "extracted_text": "Resultado fictício",
  "is_verified": false,
  "verified_at": null,
  "patient_ocr_review_required": false,
  "receipt_status": "pending",
  "receipt_confirmed_at": null,
  "clinical_status": "pending",
  "clinical_reviewed_by": null,
  "clinical_reviewed_at": null,
  "created_at": "2026-01-02T15:30:00Z"
}
```

`GET /events` devolve eventos de estado em ordem decrescente de
`(created_at, id)`; use `next_cursor` com o mesmo documento até vir `null`.
Cada item contém somente `{id, actor_id, action, created_at}`. Inclui upload,
revisão OCR, confirmação de recebimento, decisão clínica e concessão/revogação
de acesso. Auditorias anteriores à migration permanecem disponíveis. O frontend
deve usar `patient_ocr_review_required`, `receipt_status` e `clinical_status`
separadamente; não inferir decisão clínica a partir de `is_verified`.
