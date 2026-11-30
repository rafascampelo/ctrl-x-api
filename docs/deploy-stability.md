# BE-01: disponibilidade e limites operacionais

`/health` verifica somente que o processo HTTP responde. O Dockerfile o usa como
liveness. `/health/db` faz `SELECT 1`, devolve 503 sem detalhes da conexão quando
o banco falha e é a readiness do deploy Railway. O healthcheck do Railway é
executado na ativação do deploy; não substitui monitoramento contínuo.

A API usa um processo Uvicorn, com 20 segundos para encerrar requisições após
SIGTERM. O pool MySQL tem até 5 conexões permanentes e 5 excedentes por processo,
espera até 5 segundos por uma conexão, recicla conexões após 30 minutos e testa
conexões antes de usá-las. A conexão espera até 5 segundos; leitura e escrita,
até 15 segundos cada. Ajustar esses valores exige medir latência de consultas e
capacidade real do MySQL. O shutdown descarta o pool.

O OCR continua síncrono para o cliente: usa até 10 MiB de entrada, até duas
extrações simultâneas por processo e subprocesso com limite de 20 segundos.
Isso ocupa uma requisição e memória de entrada durante a extração. Observar
latência, CPU, memória e respostas 503 antes de decidir por processamento em fila.

O pre-deploy da API executa `scripts.db db:migrate` uma vez por deploy, com lock
MySQL. A inicialização das réplicas apenas confere o schema. O workflow de
produção faz um único upload; manter o autodeploy Git do Railway desativado.
O script legado `deploy_migrations.py` não participa do fluxo.

## Conferência manual no Railway

- Confirmar plano, limites de CPU/memória, número de réplicas e métricas de uso.
- Confirmar se Serverless está ativo. Se estiver, a primeira requisição após
  suspensão pode aguardar cold start. Para serviço sempre disponível, desativar
  Serverless conforme custo e plano aprovados.
- Definir timeout do pre-deploy no painel com base na duração real das migrations;
  o valor vazio não tem limite. Não elevar o healthcheck de 300 segundos sem
  identificar qual fase está lenta.
- Conferir volume persistente de documentos e sua acessibilidade em todas as
  réplicas antes de ampliar a escala.
- Conferir logs de inicialização por estágio, falhas de readiness, métricas de
  CPU/memória, reinícios/OOM e latência HTTP. Não incluir URL do banco ou dados
  clínicos nos logs.
- Considerar janela de drenagem e sobreposição dos deploys nas configurações
  Railway após medir o tempo de requisições em andamento.

As opções do painel, o plano e o desempenho real não são verificáveis pelo
repositório. Nenhuma configuração remota é alterada por esta entrega.
