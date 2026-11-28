# BE-02: segurança da API

Revisão baseada no [OWASP API Security Top 10 (2023)](https://api-security.owasp.org/editions/2023/en/0x11-t10/).
Todos os limites abaixo usam a tabela `login_limits` no MySQL, com chave
HMAC-SHA256 por escopo e identidade. Não armazenam email ou IP em claro e são
compartilhados entre réplicas que usam o mesmo banco e `SECRET_KEY`.

| Risco | Controle atual e limite |
| --- | --- |
| API1 BOLA | Services verificam paciente dono, vínculo ativo e concessão individual para documentos; testes de isolamento e revogação. |
| API2 autenticação | Argon2, JWT curto em cookie HttpOnly, sessão revogável, Origin obrigatório em mutações e limite de login de 5 tentativas/5 minutos por email. |
| API3 propriedades | Schemas Pydantic rejeitam campos extras nos corpos clínicos; respostas usam modelos explícitos. |
| API4 recursos | Cadastro: 5 tentativas/hora por email normalizado. Upload: 20 tentativas/hora por usuário, inclusive arquivos inválidos. 429 inclui `Retry-After`. Upload tem limite de 10 MiB; OCR tem limites de duração, páginas e concorrência por processo. |
| API5 funções | Rotas distinguem paciente e profissional; a autorização de recursos permanece nos services. |
| API6 fluxos sensíveis | Consentimento e revogação de vínculos; OCR exige revisão humana. |
| API7 SSRF | Não há busca de URL fornecida pelo usuário no fluxo de documentos. |
| API8 configuração | CORS explícito, Origin validado, `no-store` em `/api/v1`, `nosniff`, `Referrer-Policy`, `X-Frame-Options` e HSTS em produção. Erros de validação omitem entradas. |
| API9 inventário | Rotas em `/api/v1`; OpenAPI gerado pelo código. Documentos de desenho histórico podem divergir do código. |
| API10 terceiros | Dependências travadas em `requirements.lock`; Pillow foi atualizado de 12.3.0 para 13.0.0 após auditoria de avisos de segurança. A CI ainda não executa auditoria automatizada de vulnerabilidades. |

Consultas SQL de aplicação usam ORM/expressões parametrizadas. As poucas
instruções `text()` são constantes ou recebem parâmetros vinculados. Nomes de
arquivo são validados, o conteúdo real é conferido por assinatura e parser,
e a chave de armazenamento é aleatória. Não há transformação de HTML nos textos
clínicos: a interface deve renderizá-los como texto, sem `dangerouslySetInnerHTML`.

## Limitações restantes

- A limitação de login e cadastro por email pode ser usada para bloquear
  temporariamente aquele endereço. Ela não impede ataques distribuídos por
  muitos emails. Limitação por IP exigiria identificar com segurança o IP no
  proxy Railway, sem confiar em `X-Forwarded-For` enviado pelo cliente.
- O cadastro ainda responde 409 para email ou CREFITO duplicado. Essa diferença
  permite inferir se uma identidade já foi cadastrada; eliminar a enumeração
  exige redesenhar o contrato de cadastro e a confirmação de titularidade.
- O limite de upload aplica-se a usuários autenticados. Tráfego anônimo e JSON
  inválido de cadastro não chegam à reserva no endpoint. Proteção de borda
  requer configuração e medição na infraestrutura.
- Recuperação de senha não existe; quando implementada, deve ter limite,
  resposta indistinguível para contas existentes e inexistentes e token de uso
  único com expiração.
- Documentos privados dependem de volume persistente acessível por todas as
  réplicas. Retenção/limpeza de eventos e limites não estão automatizadas.
- HSTS presume HTTPS na borda de produção. Cabeçalhos não substituem TLS,
  autorização por recurso nem escape contextual no frontend.

## Contrato do frontend

Após 429, ler `Retry-After` (exposto no CORS) e impedir novas tentativas até
o prazo; exibir mensagem genérica. Manter `credentials: "include"`, Origin
permitido e tratamento de 401/403/404. Renderizar texto clínico e OCR como
texto comum, sem HTML. Não repetir automaticamente um upload após timeout sem
verificar se o documento foi criado, pois criação ainda não tem idempotência.
