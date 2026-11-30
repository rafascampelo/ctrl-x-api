# BE-05: identificação em vínculos

`GET /api/v1/me/professional-links` lista somente os vínculos do paciente ou
fisioterapeuta autenticado, inclusive pendentes e históricos. `POST` de
solicitação e aceite usa o mesmo `LinkResponse`. Os identificadores técnicos
`id`, `patient_id` e `professional_id` permanecem estáveis. A resposta ganha
`patient` e `professional`, cada um com somente `full_name` e `email`.

```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "patient_id": "00000000-0000-0000-0000-000000000002",
  "professional_id": "00000000-0000-0000-0000-000000000003",
  "patient": {"full_name": "Paciente Fictício", "email": "paciente@example.test"},
  "professional": {"full_name": "Fisioterapeuta Fictícia", "email": "fisio@example.test"},
  "status": "pending",
  "created_at": "2026-11-28T12:00:00Z",
  "accepted_at": null,
  "revoked_at": null,
  "closed_at": null
}
```

`status` pode ser `pending`, `active`, `rejected`, `cancelled` ou `revoked`.
Em vínculos encerrados, datas históricas permanecem conforme o fluxo atual.
Nome e email vêm dos perfis atuais, não de uma cópia histórica. O profissional
não ganha acesso a dados clínicos por uma solicitação pendente ou encerrada.
Outros usuários não podem consultar esses vínculos. Senha, hash, token,
CREFITO e dados clínicos não fazem parte deste schema.
