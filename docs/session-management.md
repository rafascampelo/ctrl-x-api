# BE-03: sessões e renovação

O login emite `ctrlx_access` (JWT, 15 minutos, `Path=/`) e `ctrlx_refresh`
(credencial opaca, `Path=/api/v1/auth`). Ambos são cookies host-only, HttpOnly,
Secure em produção, com SameSite=None entre domínios distintos. O banco guarda
somente HMAC-SHA256 do refresh, nunca o valor bruto. O acesso continua a conferir
a sessão persistida e sua revogação em cada requisição.

`POST /api/v1/auth/refresh` requer Origin permitido e cookie de refresh. Devolve
204, novos cookies e `X-Session-Remaining`; funciona mesmo se o access token
expirou. Cada uso rotaciona o refresh. A validade absoluta inicial é de 7 dias
(`REFRESH_DAYS`, 1–30); a inatividade permitida é de 24 horas
(`REFRESH_IDLE_HOURS`, 1–168). A renovação não ultrapassa o limite absoluto.
`POST /api/v1/auth/logout` revoga a sessão e remove ambos os cookies, inclusive
quando o access token expirou.

Uma segunda aba que envia o refresh anterior nos 5 segundos seguintes recebe
409, sem revogar a sessão; deve esperar a atualização do cookie pela primeira
aba e tentar novamente. Reutilização posterior de qualquer refresh já rotacionado
revoga a sessão inteira e retorna 401. Credenciais inválidas, expiradas e
revogadas retornam 401. A tabela de hashes usados deve receber política de
retenção/limpeza operacional; ela não armazena credenciais em claro.

## Frontend

Usar `credentials: "include"` e Origin do navegador. Antes de enviar um
formulário longo, chamar refresh; em 401 de uma requisição protegida, chamar
refresh uma vez e repetir apenas operações idempotentes. Serializar refresh
entre abas com BroadcastChannel ou mecanismo equivalente e tratar 409 com
nova tentativa curta. Não guardar tokens em localStorage. Preservar rascunhos
de formulários localmente de modo apropriado à sensibilidade dos dados; evitar
persistir conteúdo clínico em armazenamento do navegador sem desenho de
privacidade específico. A API não salva rascunhos automaticamente.

Entre Vercel e Railway nos domínios padrão, Safari/iOS pode bloquear cookies
de terceiros. Para confiabilidade, usar domínios próprios no mesmo site ou proxy
de mesma origem; validar o fluxo em dispositivo real. CORS e Origin devem listar
a origem exata do frontend. Esta entrega não altera o frontend nem o painel.
