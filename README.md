# Lux — Inteligência Cadastral, Governança de RCAs e SDR

Plataforma **CRM-agnóstica** para saneamento de cadastros, definição de propriedade de contatos/RCAs, distribuição idempotente de leads e operação de SDR com conformidade WhatsApp Business.

## Arquitetura

- `lux/db.py`: Persistência SQLite com trilha de auditoria (`audit_log`), histórico de propriedade (`ownership_history`), evidências (`verification_evidences`) e tabela de tarifas WhatsApp (`whatsapp_pricing_table`).
- `lux/sanitization.py`: Normalização E.164, validação de telefones, detecção de telefones de RCAs, centrais legítimas, duplicidades e envio obrigatório de conflitos para a fila de revisão humana (`review_queue`).
- `lux/sdr.py`: Pipeline idempotente (`idempotency_events`), qualificação, distribuição, transbordo humano na exceção e atribuição de vendas com os 3 papéis separados (`relationship_rca_id`, `opportunity_owner`, `sale_owner`).
- `lux/whatsapp.py`: Controle de `opt-in`/`opt-out`, exigência de templates aprovados e cálculo de custo por categoria/mercado sem assumir gratuidade na janela de 24h.
- `lux/connectors.py`: Interface `CRMConnector` + adaptador `CSVConnector` para plugar qualquer CRM.
- `lux/app.py` e `lux/static/index.html`: API FastAPI e painel operacional.

## Como executar localmente

```powershell
uvicorn lux.app:app --reload
```

Acesse o painel em `http://127.0.0.1:8000` e a documentação interativa da API em `http://127.0.0.1:8000/docs`.

## Como rodar os testes

```powershell
python -m unittest discover -s tests -v
```

## Deploy (Apresentação / Demo)

- **Página do Produto (Strata Intelligence):** `/apresentacao`
- **Tour Guiado (6 Passos):** `/?tour=1`
- **Vercel (Demo rápida):** O projeto já inclui `api/index.py`, `vercel.json` e `requirements.txt`. Em ambiente Vercel, o LUX usa `/tmp/lux.db` com *auto-seed* automático no cold start (estado efêmero de demonstração).
- **Render (Persistente):** Use `render.yaml` (`uvicorn lux.app:app --host 0.0.0.0 --port $PORT`).

