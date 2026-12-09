"""FastAPI application for Lux — Saneamento Cadastral, Governança RBAC de RCAs, FinOps WhatsApp e SDR."""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from lux.connectors import CSVConnector
from lux.db import DEFAULT_DB_PATH, db_session, init_db, log_audit, utc_now_iso
from lux.models import (
    ContactAssignRCARequest,
    ContactIngestItem,
    ContactOptInRequest,
    LeadHandoffRequest,
    LeadIngestRequest,
    LeadSLABreachRequest,
    LegitimateCentralCreate,
    RCACreate,
    ReviewResolution,
    SaleAttributionRequest,
    WhatsAppBudgetUpdate,
    WhatsAppInboundRequest,
    WhatsAppOptOutRequest,
    WhatsAppOutboundRequest,
    WhatsAppTemplateCreate,
)
from lux.sanitization import ingest_and_sanitize_contact, normalize_phone, resolve_review_case
from lux.sdr import (
    build_handoff_dossier,
    ingest_lead_idempotent,
    manage_lead_handoff,
    receive_inbound_message,
    record_sale_attribution,
    trigger_lead_sla_breach,
)
from lux.whatsapp import (
    create_whatsapp_template,
    get_whatsapp_finops_summary,
    register_opt_out,
    send_whatsapp_message,
    update_whatsapp_budget,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _extract_rbac(request: Request) -> tuple[str, int | None]:
    """Extract simulated/active RBAC role and optional RCA scope from request headers."""
    role = (request.headers.get("X-Lux-Role") or "manager").strip().lower()
    if role not in {"manager", "central", "rca"}:
        role = "manager"
    raw_rca = request.headers.get("X-Lux-RCA-Id")
    rca_id: int | None = None
    if raw_rca and raw_rca.strip().isdigit():
        rca_id = int(raw_rca.strip())
    return role, rca_id


def _require_manager(request: Request, action_desc: str) -> None:
    role, _ = _extract_rbac(request)
    if role != "manager":
        raise HTTPException(
            status_code=403,
            detail=f"Bloqueio RBAC ({role.upper()}): apenas perfil Diretoria/Governança pode {action_desc}.",
        )


def _fetch_contact_snapshot(conn, contact_id: int | None) -> dict[str, Any] | None:
    if not contact_id:
        return None
    row = conn.execute(
        """
        SELECT
            c.id, c.name, c.email, c.role, c.ownership_status, c.opt_in, c.opt_out, c.created_at,
            comp.id AS company_id, comp.name AS company_name, comp.cnpj AS company_cnpj, comp.brand,
            r.id AS rca_id, r.code AS rca_code, r.name AS rca_name, r.region AS rca_region,
            cp.raw_phone, cp.phone_e164, cp.classification, cp.is_valid, cp.source
        FROM contacts c
        LEFT JOIN companies comp ON comp.id = c.company_id
        LEFT JOIN rcas r ON r.id = c.owner_rca_id
        LEFT JOIN contact_phones cp ON cp.contact_id = c.id
        WHERE c.id = ?
        """,
        (contact_id,),
    ).fetchone()
    return dict(row) if row else None


def create_app(db_path: str | Path | None = None) -> FastAPI:
    resolved_db = Path(db_path) if db_path else Path(os.environ.get("LUX_DB_PATH", DEFAULT_DB_PATH))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        init_db(resolved_db)
        if os.environ.get("VERCEL") or os.environ.get("LUX_AUTO_SEED") == "1":
            seed_demo_data()
        yield

    app = FastAPI(
        title="Verus — Inteligência Cadastral, Governança de RCAs e SDR",
        version="0.3.0",
        lifespan=lifespan,
    )

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def root() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/apresentacao", include_in_schema=False)
    def presentation_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "apresentacao.html")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "lux"}

    @app.get("/api/dashboard/metrics")
    def dashboard_metrics(request: Request) -> dict[str, Any]:
        role, rca_id = _extract_rbac(request)
        with db_session(resolved_db) as conn:
            if role == "rca" and rca_id is not None:
                contacts_total = conn.execute(
                    "SELECT COUNT(*) AS c FROM contacts WHERE owner_rca_id = ?", (rca_id,)
                ).fetchone()["c"]
                companies_total = conn.execute(
                    "SELECT COUNT(DISTINCT company_id) AS c FROM contacts WHERE owner_rca_id = ? AND company_id IS NOT NULL",
                    (rca_id,),
                ).fetchone()["c"]
                rcas_total = 1
                pending_reviews = 0
                resolved_reviews = 0
                high_reviews = 0

                leads_total = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE owner_rca_id = ?", (rca_id,)
                ).fetchone()["c"]
                handoffs = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE owner_rca_id = ? AND status IN ('exception_human_handoff', 'in_human_attendance')",
                    (rca_id,),
                ).fetchone()["c"]
                sla_breaches = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE owner_rca_id = ? AND sla_breached = 1",
                    (rca_id,),
                ).fetchone()["c"]
                qualified_leads = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE owner_rca_id = ? AND (qualification_score >= 60 OR status IN ('qualified_and_distributed', 'converted'))",
                    (rca_id,),
                ).fetchone()["c"]
                converted_leads = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE owner_rca_id = ? AND status = 'converted'",
                    (rca_id,),
                ).fetchone()["c"]
                distributed_leads = leads_total

                whatsapp_cost = conn.execute(
                    """
                    SELECT COALESCE(SUM(wm.cost_brl), 0) AS s
                    FROM whatsapp_messages wm
                    JOIN leads l ON l.id = wm.lead_id
                    WHERE l.owner_rca_id = ?
                    """,
                    (rca_id,),
                ).fetchone()["s"]
                whatsapp_outbound = conn.execute(
                    """
                    SELECT COUNT(*) AS c
                    FROM whatsapp_messages wm
                    JOIN leads l ON l.id = wm.lead_id
                    WHERE l.owner_rca_id = ? AND wm.direction = 'outbound'
                    """,
                    (rca_id,),
                ).fetchone()["c"]
                sales_total = conn.execute(
                    "SELECT COALESCE(SUM(amount_brl), 0) AS s FROM sales_attributions WHERE relationship_rca_id = ?",
                    (rca_id,),
                ).fetchone()["s"]
                commissions_total = conn.execute(
                    "SELECT COALESCE(SUM(rca_commission_brl), 0) AS s FROM sales_attributions WHERE relationship_rca_id = ?",
                    (rca_id,),
                ).fetchone()["s"]
                sales_count = conn.execute(
                    "SELECT COUNT(*) AS c FROM sales_attributions WHERE relationship_rca_id = ?",
                    (rca_id,),
                ).fetchone()["c"]
                classifications = conn.execute(
                    """
                    SELECT cp.classification, COUNT(*) AS count
                    FROM contact_phones cp
                    JOIN contacts c ON c.id = cp.contact_id
                    WHERE c.owner_rca_id = ?
                    GROUP BY cp.classification
                    """,
                    (rca_id,),
                ).fetchall()
                valid_phones = conn.execute(
                    "SELECT COUNT(*) AS c FROM contact_phones cp JOIN contacts c ON c.id = cp.contact_id WHERE c.owner_rca_id = ? AND cp.is_valid = 1",
                    (rca_id,),
                ).fetchone()["c"]
                clean_phones = conn.execute(
                    "SELECT COUNT(*) AS c FROM contact_phones cp JOIN contacts c ON c.id = cp.contact_id WHERE c.owner_rca_id = ? AND cp.classification IN ('valid_unique', 'legitimate_central')",
                    (rca_id,),
                ).fetchone()["c"]
                assigned_contacts = contacts_total
                opt_in_contacts = conn.execute(
                    "SELECT COUNT(*) AS c FROM contacts WHERE owner_rca_id = ? AND opt_in = 1 AND opt_out = 0",
                    (rca_id,),
                ).fetchone()["c"]
                opt_out_contacts = conn.execute(
                    "SELECT COUNT(*) AS c FROM contacts WHERE owner_rca_id = ? AND opt_out = 1",
                    (rca_id,),
                ).fetchone()["c"]
                wa_by_cat = []
            else:
                contacts_total = conn.execute("SELECT COUNT(*) AS c FROM contacts").fetchone()["c"]
                companies_total = conn.execute("SELECT COUNT(*) AS c FROM companies").fetchone()["c"]
                rcas_total = conn.execute("SELECT COUNT(*) AS c FROM rcas WHERE active = 1").fetchone()["c"]
                pending_reviews = conn.execute("SELECT COUNT(*) AS c FROM review_queue WHERE status = 'pending'").fetchone()["c"]
                resolved_reviews = conn.execute("SELECT COUNT(*) AS c FROM review_queue WHERE status = 'resolved'").fetchone()["c"]
                high_reviews = conn.execute(
                    "SELECT COUNT(*) AS c FROM review_queue WHERE status = 'pending' AND severity = 'high'"
                ).fetchone()["c"]

                leads_total = conn.execute("SELECT COUNT(*) AS c FROM leads").fetchone()["c"]
                handoffs = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE status IN ('exception_human_handoff', 'in_human_attendance')"
                ).fetchone()["c"]
                sla_breaches = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE sla_breached = 1"
                ).fetchone()["c"]
                qualified_leads = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE qualification_score >= 60 OR status IN ('qualified_and_distributed', 'converted')"
                ).fetchone()["c"]
                converted_leads = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE status = 'converted'"
                ).fetchone()["c"]
                distributed_leads = conn.execute(
                    "SELECT COUNT(*) AS c FROM leads WHERE owner_rca_id IS NOT NULL"
                ).fetchone()["c"]

                whatsapp_cost = conn.execute("SELECT COALESCE(SUM(cost_brl), 0) AS s FROM whatsapp_messages").fetchone()["s"]
                whatsapp_outbound = conn.execute(
                    "SELECT COUNT(*) AS c FROM whatsapp_messages WHERE direction = 'outbound'"
                ).fetchone()["c"]
                sales_total = conn.execute("SELECT COALESCE(SUM(amount_brl), 0) AS s FROM sales_attributions").fetchone()["s"]
                commissions_total = conn.execute(
                    "SELECT COALESCE(SUM(commission_brl), 0) AS s FROM sales_attributions"
                ).fetchone()["s"]
                sales_count = conn.execute("SELECT COUNT(*) AS c FROM sales_attributions").fetchone()["c"]

                classifications = conn.execute(
                    "SELECT classification, COUNT(*) AS count FROM contact_phones GROUP BY classification"
                ).fetchall()

                valid_phones = conn.execute("SELECT COUNT(*) AS c FROM contact_phones WHERE is_valid = 1").fetchone()["c"]
                clean_phones = conn.execute(
                    "SELECT COUNT(*) AS c FROM contact_phones WHERE classification IN ('valid_unique', 'legitimate_central')"
                ).fetchone()["c"]
                assigned_contacts = conn.execute(
                    "SELECT COUNT(*) AS c FROM contacts WHERE owner_rca_id IS NOT NULL"
                ).fetchone()["c"]
                opt_in_contacts = conn.execute(
                    "SELECT COUNT(*) AS c FROM contacts WHERE opt_in = 1 AND opt_out = 0"
                ).fetchone()["c"]
                opt_out_contacts = conn.execute(
                    "SELECT COUNT(*) AS c FROM contacts WHERE opt_out = 1"
                ).fetchone()["c"]
                wa_by_cat = conn.execute(
                    """
                    SELECT category, COUNT(*) AS count, COALESCE(SUM(cost_brl), 0) AS cost_brl
                    FROM whatsapp_messages
                    WHERE direction = 'outbound'
                    GROUP BY category
                    """
                ).fetchall()

            if contacts_total > 0:
                health_score = round(
                    ((clean_phones / contacts_total) * 0.5 + (assigned_contacts / contacts_total) * 0.3 + (opt_in_contacts / contacts_total) * 0.2)
                    * 100
                )
            else:
                health_score = 100

            return {
                "rbac_role": role,
                "rbac_rca_id": rca_id,
                "companies": companies_total,
                "contacts": contacts_total,
                "rcas": rcas_total,
                "pending_reviews": pending_reviews,
                "resolved_reviews": resolved_reviews,
                "high_severity_reviews": high_reviews,
                "leads": leads_total,
                "human_handoffs": handoffs,
                "sla_breaches": sla_breaches,
                "whatsapp_cost_brl": round(float(whatsapp_cost), 2),
                "whatsapp_outbound_count": whatsapp_outbound,
                "sales_total_brl": round(float(sales_total), 2),
                "commissions_total_brl": round(float(commissions_total), 2),
                "sales_count": sales_count,
                "phone_classifications": [dict(r) for r in classifications],
                "lead_funnel": {
                    "received": leads_total,
                    "distributed": distributed_leads,
                    "qualified": qualified_leads,
                    "converted": converted_leads,
                    "human_handoff": handoffs,
                },
                "data_quality": {
                    "health_score": health_score,
                    "valid_phones": valid_phones,
                    "clean_phones": clean_phones,
                    "assigned_contacts": assigned_contacts,
                    "opt_in_contacts": opt_in_contacts,
                    "opt_out_contacts": opt_out_contacts,
                },
                "whatsapp_by_category": [dict(r) for r in wa_by_cat],
            }

    @app.post("/api/rcas")
    def create_rca(req: RCACreate, request: Request) -> dict[str, Any]:
        _require_manager(request, "cadastrar novos RCAs")
        now = utc_now_iso()
        with db_session(resolved_db) as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO rcas (code, name, email, region, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                    (req.code.strip(), req.name.strip(), req.email, req.region, now),
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Não foi possível cadastrar o RCA: {exc}") from exc
            rca_id = int(cur.lastrowid)
            registered_phones: list[str] = []
            for raw in req.phones:
                e164, ok, reason = normalize_phone(raw)
                if not ok or not e164:
                    raise HTTPException(status_code=400, detail=f"Telefone inválido '{raw}': {reason}")
                conn.execute(
                    "INSERT OR IGNORE INTO rca_phones (rca_id, phone_e164, verified_at) VALUES (?, ?, ?)",
                    (rca_id, e164, now),
                )
                registered_phones.append(e164)
            log_audit(
                conn,
                actor="painel_admin",
                action="rca_created",
                entity_type="rca",
                entity_id=rca_id,
                details={"code": req.code, "name": req.name, "phones": registered_phones},
            )
            return {"rca_id": rca_id, "code": req.code, "phones": registered_phones}

    @app.get("/api/rcas")
    def list_rcas() -> list[dict[str, Any]]:
        with db_session(resolved_db) as conn:
            rows = conn.execute(
                """
                SELECT
                    r.*,
                    GROUP_CONCAT(DISTINCT rp.phone_e164) AS phones,
                    (SELECT COUNT(*) FROM contacts c WHERE c.owner_rca_id = r.id) AS contacts_count,
                    (SELECT COUNT(*) FROM leads l WHERE l.owner_rca_id = r.id) AS leads_count
                FROM rcas r
                LEFT JOIN rca_phones rp ON rp.rca_id = r.id
                GROUP BY r.id
                ORDER BY r.id DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    @app.get("/api/centrals")
    def list_centrals() -> list[dict[str, Any]]:
        with db_session(resolved_db) as conn:
            rows = conn.execute(
                """
                SELECT lc.*, comp.name AS company_name
                FROM legitimate_centrals lc
                LEFT JOIN companies comp ON comp.id = lc.company_id
                ORDER BY lc.id DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    @app.post("/api/centrals")
    def create_central(req: LegitimateCentralCreate, request: Request) -> dict[str, Any]:
        _require_manager(request, "homologar centrais telefônicas")
        e164, ok, reason = normalize_phone(req.phone)
        if not ok or not e164:
            raise HTTPException(status_code=400, detail=f"Telefone de central inválido '{req.phone}': {reason}")
        with db_session(resolved_db) as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO legitimate_centrals (company_id, label, phone_e164, evidence_source, verified_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (req.company_id, req.label, e164, req.evidence_source, utc_now_iso()),
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Central já cadastrada ou inválida: {exc}") from exc
            central_id = int(cur.lastrowid)
            log_audit(
                conn,
                actor="painel_admin",
                action="central_created",
                entity_type="legitimate_central",
                entity_id=central_id,
                details={"label": req.label, "phone_e164": e164, "evidence_source": req.evidence_source},
            )
            return {"central_id": central_id, "phone_e164": e164}

    @app.get("/api/contacts")
    def list_contacts(request: Request) -> list[dict[str, Any]]:
        role, rca_id = _extract_rbac(request)
        where_clause = "WHERE c.owner_rca_id = ?" if (role == "rca" and rca_id is not None) else ""
        params = (rca_id,) if where_clause else ()
        with db_session(resolved_db) as conn:
            rows = conn.execute(
                f"""
                SELECT
                    c.*,
                    comp.name AS company_name,
                    comp.cnpj AS company_cnpj,
                    comp.brand AS brand,
                    r.code AS rca_code,
                    r.name AS rca_name,
                    r.region AS rca_region,
                    cp.raw_phone,
                    cp.phone_e164,
                    cp.classification,
                    cp.is_valid,
                    cp.validation_reason,
                    cp.source AS phone_source,
                    cp.verified_at
                FROM contacts c
                LEFT JOIN companies comp ON comp.id = c.company_id
                LEFT JOIN rcas r ON r.id = c.owner_rca_id
                LEFT JOIN contact_phones cp ON cp.contact_id = c.id
                {where_clause}
                ORDER BY c.id DESC
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    @app.get("/api/contacts/{contact_id}/history")
    def contact_history(contact_id: int) -> dict[str, Any]:
        with db_session(resolved_db) as conn:
            history = conn.execute(
                """
                SELECT oh.*, r_prev.name AS previous_rca_name, r_new.name AS new_rca_name
                FROM ownership_history oh
                LEFT JOIN rcas r_prev ON r_prev.id = oh.previous_rca_id
                LEFT JOIN rcas r_new ON r_new.id = oh.new_rca_id
                WHERE oh.contact_id = ?
                ORDER BY oh.id DESC
                """,
                (contact_id,),
            ).fetchall()
            evidences = conn.execute(
                """
                SELECT * FROM verification_evidences
                WHERE entity_type = 'contact' AND entity_id = ?
                ORDER BY id DESC
                """,
                (contact_id,),
            ).fetchall()
            return {
                "ownership_history": [dict(r) for r in history],
                "evidences": [dict(r) for r in evidences],
            }

    @app.get("/api/contacts/{contact_id}/360")
    def contact_360(contact_id: int, request: Request) -> dict[str, Any]:
        role, rca_id = _extract_rbac(request)
        with db_session(resolved_db) as conn:
            contact = _fetch_contact_snapshot(conn, contact_id)
            if not contact:
                raise HTTPException(status_code=404, detail="Contato não encontrado")
            if role == "rca" and rca_id is not None and contact.get("rca_id") != rca_id:
                raise HTTPException(
                    status_code=403,
                    detail="Isolamento LGPD/RBAC: RCA só pode inspecionar contatos da própria carteira.",
                )

            peers = []
            if contact.get("company_id"):
                peer_where = "AND c.owner_rca_id = ?" if (role == "rca" and rca_id is not None) else ""
                peer_params = (contact["company_id"], contact_id, rca_id) if peer_where else (contact["company_id"], contact_id)
                peer_rows = conn.execute(
                    f"""
                    SELECT c.id, c.name, c.role, c.email, cp.phone_e164, cp.raw_phone, cp.classification, r.name AS rca_name
                    FROM contacts c
                    LEFT JOIN contact_phones cp ON cp.contact_id = c.id
                    LEFT JOIN rcas r ON r.id = c.owner_rca_id
                    WHERE c.company_id = ? AND c.id != ? {peer_where}
                    ORDER BY c.id DESC
                    """,
                    peer_params,
                ).fetchall()
                peers = [dict(r) for r in peer_rows]

            history = conn.execute(
                """
                SELECT oh.*, r_prev.name AS previous_rca_name, r_prev.code AS previous_rca_code,
                       r_new.name AS new_rca_name, r_new.code AS new_rca_code
                FROM ownership_history oh
                LEFT JOIN rcas r_prev ON r_prev.id = oh.previous_rca_id
                LEFT JOIN rcas r_new ON r_new.id = oh.new_rca_id
                WHERE oh.contact_id = ?
                ORDER BY oh.id DESC
                """,
                (contact_id,),
            ).fetchall()

            evidences = conn.execute(
                """
                SELECT * FROM verification_evidences
                WHERE entity_type = 'contact' AND entity_id = ?
                ORDER BY id DESC
                """,
                (contact_id,),
            ).fetchall()

            leads = conn.execute(
                """
                SELECT l.*, r.name AS rca_name
                FROM leads l
                LEFT JOIN rcas r ON r.id = l.owner_rca_id
                WHERE l.contact_id = ?
                ORDER BY l.id DESC
                """,
                (contact_id,),
            ).fetchall()

            messages = conn.execute(
                """
                SELECT * FROM whatsapp_messages
                WHERE contact_id = ?
                ORDER BY id DESC
                LIMIT 30
                """,
                (contact_id,),
            ).fetchall()

            return {
                "contact": contact,
                "company_peers": peers,
                "ownership_history": [dict(r) for r in history],
                "evidences": [dict(r) for r in evidences],
                "leads": [dict(r) for r in leads],
                "whatsapp_messages": [dict(r) for r in messages],
            }

    @app.post("/api/contacts/{contact_id}/assign-rca")
    def assign_contact_rca(contact_id: int, req: ContactAssignRCARequest, request: Request) -> dict[str, Any]:
        _require_manager(request, "alterar ou transferir a propriedade de carteira de um RCA")
        now = utc_now_iso()
        with db_session(resolved_db) as conn:
            c_row = conn.execute("SELECT id, owner_rca_id FROM contacts WHERE id = ?", (contact_id,)).fetchone()
            if not c_row:
                raise HTTPException(status_code=404, detail="Contato não encontrado")
            if req.rca_id is not None:
                rca_exists = conn.execute("SELECT id FROM rcas WHERE id = ?", (req.rca_id,)).fetchone()
                if not rca_exists:
                    raise HTTPException(status_code=400, detail="RCA informado não existe")

            prev_rca = c_row["owner_rca_id"]
            ev_cur = conn.execute(
                """
                INSERT INTO verification_evidences (entity_type, entity_id, source, evidence_type, payload_json, verified_at, created_at)
                VALUES ('contact', ?, 'painel_360', 'ownership_transfer', ?, ?, ?)
                """,
                (
                    contact_id,
                    json.dumps({"decided_by": req.decided_by, "reason": req.reason, "new_rca_id": req.rca_id}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            ev_id = int(ev_cur.lastrowid)
            new_status = "assigned" if req.rca_id is not None else "unassigned"
            conn.execute(
                "UPDATE contacts SET owner_rca_id = ?, ownership_status = ? WHERE id = ?",
                (req.rca_id, new_status, contact_id),
            )
            conn.execute(
                """
                INSERT INTO ownership_history (contact_id, previous_rca_id, new_rca_id, reason, decided_by, evidence_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (contact_id, prev_rca, req.rca_id, req.reason, req.decided_by, ev_id, now),
            )
            log_audit(
                conn,
                actor=req.decided_by,
                action="ownership_transferred",
                entity_type="contact",
                entity_id=contact_id,
                details={"previous_rca_id": prev_rca, "new_rca_id": req.rca_id, "reason": req.reason},
            )
            return {"contact_id": contact_id, "owner_rca_id": req.rca_id, "ownership_status": new_status}

    @app.post("/api/contacts/{contact_id}/opt-in")
    def update_contact_opt_in(contact_id: int, req: ContactOptInRequest) -> dict[str, Any]:
        now = utc_now_iso()
        with db_session(resolved_db) as conn:
            c_row = conn.execute("SELECT id FROM contacts WHERE id = ?", (contact_id,)).fetchone()
            if not c_row:
                raise HTTPException(status_code=404, detail="Contato não encontrado")
            if req.opt_in:
                conn.execute(
                    "UPDATE contacts SET opt_in = 1, opt_in_source = ?, opt_in_at = ?, opt_out = 0, opt_out_at = NULL WHERE id = ?",
                    (req.source, now, contact_id),
                )
            else:
                conn.execute("UPDATE contacts SET opt_in = 0 WHERE id = ?", (contact_id,))
            log_audit(
                conn,
                actor=req.actor,
                action="whatsapp_opt_in_updated",
                entity_type="contact",
                entity_id=contact_id,
                details={"opt_in": req.opt_in, "source": req.source},
            )
            return {"contact_id": contact_id, "opt_in": req.opt_in}

    @app.post("/api/sanitization/ingest")
    def ingest_contacts(items: list[ContactIngestItem], request: Request) -> dict[str, Any]:
        role, _ = _extract_rbac(request)
        if role == "rca":
            raise HTTPException(status_code=403, detail="Bloqueio RBAC: importação cadastral restrita à Governança/Central.")
        with db_session(resolved_db) as conn:
            results = [ingest_and_sanitize_contact(conn, item) for item in items]
        return {"processed": len(results), "results": results}

    @app.post("/api/sanitization/ingest-csv")
    def ingest_csv(payload: dict[str, str], request: Request) -> dict[str, Any]:
        role, _ = _extract_rbac(request)
        if role == "rca":
            raise HTTPException(status_code=403, detail="Bloqueio RBAC: importação CSV restrita à Governança/Central.")
        csv_text = payload.get("csv", "")
        if not csv_text.strip():
            raise HTTPException(status_code=400, detail="Field 'csv' is required")
        connector = CSVConnector()
        items = connector.parse_contacts(csv_text)
        with db_session(resolved_db) as conn:
            results = [ingest_and_sanitize_contact(conn, item) for item in items]
        return {"processed": len(results), "results": results}

    @app.get("/api/reviews")
    def list_reviews(request: Request, status: str = "pending") -> list[dict[str, Any]]:
        role, _ = _extract_rbac(request)
        if role == "rca":
            return []
        with db_session(resolved_db) as conn:
            if status == "all":
                rows = conn.execute("SELECT * FROM review_queue ORDER BY id DESC").fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM review_queue WHERE status = ? ORDER BY id DESC",
                    (status,),
                ).fetchall()

            enriched: list[dict[str, Any]] = []
            for r in rows:
                item = dict(r)
                try:
                    payload = json.loads(item["payload_json"])
                except Exception:
                    payload = {}

                subject_id = payload.get("contact_id") or payload.get("new_contact_id")
                subject = _fetch_contact_snapshot(conn, subject_id)

                counterparts: list[dict[str, Any]] = []
                if item["case_type"] == "rca_phone_collision" and payload.get("matched_rca_id"):
                    rca_row = conn.execute(
                        "SELECT * FROM rcas WHERE id = ?",
                        (payload["matched_rca_id"],),
                    ).fetchone()
                    if rca_row:
                        counterparts.append(
                            {
                                "record_type": "rca",
                                "title": f"RCA {rca_row['code']} — {rca_row['name']}",
                                "company_name": "Representante Comercial (Base Interna)",
                                "company_cnpj": "-",
                                "phone_e164": payload.get("phone_e164"),
                                "rca_name": f"{rca_row['name']} ({rca_row['code']})",
                                "region": rca_row["region"],
                                "email": rca_row["email"],
                            }
                        )
                for m in payload.get("existing_matches", []):
                    snap = _fetch_contact_snapshot(conn, m.get("contact_id"))
                    if snap:
                        snap["record_type"] = "contact"
                        counterparts.append(snap)

                item["comparison"] = {
                    "subject": subject,
                    "counterparts": counterparts,
                }
                enriched.append(item)
            return enriched

    @app.post("/api/reviews/{review_id}/resolve")
    def resolve_review(review_id: int, req: ReviewResolution, request: Request) -> dict[str, Any]:
        role, _ = _extract_rbac(request)
        if role == "rca":
            raise HTTPException(status_code=403, detail="Bloqueio RBAC: RCAs não podem decidir conflitos cadastrais.")
        if role == "central" and req.resolution_action == "assign_rca":
            raise HTTPException(
                status_code=403,
                detail="Bloqueio RBAC (Atendimento Central): atribuição de carteira RCA exige aprovação da Diretoria/Governança.",
            )
        with db_session(resolved_db) as conn:
            try:
                return resolve_review_case(conn, review_id, req)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sdr/leads")
    def ingest_lead(req: LeadIngestRequest) -> dict[str, Any]:
        with db_session(resolved_db) as conn:
            try:
                return ingest_lead_idempotent(conn, req)
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/sdr/leads")
    def list_leads(request: Request) -> list[dict[str, Any]]:
        role, rca_id = _extract_rbac(request)
        where_clause = "WHERE l.owner_rca_id = ?" if (role == "rca" and rca_id is not None) else ""
        params = (rca_id,) if where_clause else ()
        with db_session(resolved_db) as conn:
            rows = conn.execute(
                f"""
                SELECT
                    l.*,
                    comp.name AS company_name,
                    comp.cnpj AS company_cnpj,
                    c.name AS contact_name,
                    c.opt_in AS contact_opt_in,
                    c.opt_out AS contact_opt_out,
                    r.code AS rca_code,
                    r.name AS rca_name,
                    r.region AS rca_region,
                    (SELECT COUNT(*) FROM whatsapp_messages wm WHERE wm.lead_id = l.id) AS message_count,
                    (SELECT COALESCE(SUM(wm.cost_brl), 0) FROM whatsapp_messages wm WHERE wm.lead_id = l.id) AS total_wa_cost_brl
                FROM leads l
                LEFT JOIN companies comp ON comp.id = l.company_id
                LEFT JOIN contacts c ON c.id = l.contact_id
                LEFT JOIN rcas r ON r.id = l.owner_rca_id
                {where_clause}
                ORDER BY l.id DESC
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    @app.get("/api/sdr/leads/{lead_id}/dossier")
    def lead_dossier(lead_id: int, request: Request) -> dict[str, Any]:
        role, rca_id = _extract_rbac(request)
        with db_session(resolved_db) as conn:
            if role == "rca" and rca_id is not None:
                l_row = conn.execute("SELECT owner_rca_id FROM leads WHERE id = ?", (lead_id,)).fetchone()
                if l_row and l_row["owner_rca_id"] != rca_id:
                    raise HTTPException(status_code=403, detail="Isolamento RBAC: lead pertence a outra carteira.")
            try:
                return build_handoff_dossier(conn, lead_id)
            except ValueError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sdr/leads/{lead_id}/sla-breach")
    def lead_sla_breach(lead_id: int, req: LeadSLABreachRequest, request: Request) -> dict[str, Any]:
        role, _ = _extract_rbac(request)
        if role == "rca":
            raise HTTPException(status_code=403, detail="Bloqueio RBAC: resgate de SLA é operado pela Central/Governança.")
        with db_session(resolved_db) as conn:
            try:
                return trigger_lead_sla_breach(conn, lead_id, req.rescued_by, req.reason)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/sdr/leads/{lead_id}/handoff")
    def lead_handoff(lead_id: int, req: LeadHandoffRequest) -> dict[str, Any]:
        with db_session(resolved_db) as conn:
            try:
                return manage_lead_handoff(conn, lead_id, req.action, req.operator, req.note)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/whatsapp/send")
    def whatsapp_send(req: WhatsAppOutboundRequest) -> dict[str, Any]:
        with db_session(resolved_db) as conn:
            try:
                return send_whatsapp_message(conn, req)
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/whatsapp/inbound")
    def whatsapp_inbound(req: WhatsAppInboundRequest) -> dict[str, Any]:
        with db_session(resolved_db) as conn:
            try:
                return receive_inbound_message(conn, req.lead_id, req.body)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/whatsapp/opt-out")
    def whatsapp_opt_out(req: WhatsAppOptOutRequest) -> dict[str, Any]:
        with db_session(resolved_db) as conn:
            try:
                return register_opt_out(conn, req.contact_id, req.reason)
            except ValueError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/whatsapp/finops")
    def whatsapp_finops(market: str = "BR") -> dict[str, Any]:
        with db_session(resolved_db) as conn:
            return get_whatsapp_finops_summary(conn, market)

    @app.post("/api/whatsapp/templates")
    def whatsapp_create_template(req: WhatsAppTemplateCreate, request: Request) -> dict[str, Any]:
        _require_manager(request, "homologar templates corporativos da Meta")
        with db_session(resolved_db) as conn:
            try:
                return create_whatsapp_template(conn, req)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Erro ao cadastrar template: {exc}") from exc

    @app.post("/api/whatsapp/budget")
    def whatsapp_update_budget(req: WhatsAppBudgetUpdate, request: Request) -> dict[str, Any]:
        _require_manager(request, "alterar o teto orçamentário FinOps do WhatsApp")
        with db_session(resolved_db) as conn:
            return update_whatsapp_budget(conn, req)

    @app.post("/api/sales/attribute")
    def attribute_sale(req: SaleAttributionRequest) -> dict[str, Any]:
        with db_session(resolved_db) as conn:
            try:
                return record_sale_attribution(conn, req)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/whatsapp/messages")
    def list_whatsapp_messages(lead_id: int | None = None) -> list[dict[str, Any]]:
        with db_session(resolved_db) as conn:
            if lead_id is not None:
                rows = conn.execute(
                    """
                    SELECT wm.*, c.name AS contact_name
                    FROM whatsapp_messages wm
                    LEFT JOIN contacts c ON c.id = wm.contact_id
                    WHERE wm.lead_id = ?
                    ORDER BY wm.id ASC
                    """,
                    (lead_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT wm.*, c.name AS contact_name
                    FROM whatsapp_messages wm
                    LEFT JOIN contacts c ON c.id = wm.contact_id
                    ORDER BY wm.id DESC
                    LIMIT 150
                    """
                ).fetchall()
            return [dict(r) for r in rows]

    @app.get("/api/sales")
    def list_sales(request: Request) -> list[dict[str, Any]]:
        role, rca_id = _extract_rbac(request)
        where_clause = "WHERE sa.relationship_rca_id = ?" if (role == "rca" and rca_id is not None) else ""
        params = (rca_id,) if where_clause else ()
        with db_session(resolved_db) as conn:
            rows = conn.execute(
                f"""
                SELECT sa.*, r.name AS relationship_rca_name, r.code AS relationship_rca_code,
                       comp.name AS company_name, l.raw_name AS lead_name
                FROM sales_attributions sa
                LEFT JOIN rcas r ON r.id = sa.relationship_rca_id
                LEFT JOIN companies comp ON comp.id = sa.company_id
                LEFT JOIN leads l ON l.id = sa.lead_id
                {where_clause}
                ORDER BY sa.id DESC
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    @app.get("/api/ownership-history")
    def list_ownership_history(request: Request, limit: int = 100) -> list[dict[str, Any]]:
        role, rca_id = _extract_rbac(request)
        where_clause = (
            "WHERE (oh.previous_rca_id = ? OR oh.new_rca_id = ?)"
            if (role == "rca" and rca_id is not None)
            else ""
        )
        params: tuple[Any, ...] = (rca_id, rca_id, min(limit, 300)) if where_clause else (min(limit, 300),)
        with db_session(resolved_db) as conn:
            rows = conn.execute(
                f"""
                SELECT
                    oh.*,
                    c.name AS contact_name,
                    comp.name AS company_name,
                    r_prev.name AS previous_rca_name,
                    r_prev.code AS previous_rca_code,
                    r_new.name AS new_rca_name,
                    r_new.code AS new_rca_code
                FROM ownership_history oh
                LEFT JOIN contacts c ON c.id = oh.contact_id
                LEFT JOIN companies comp ON comp.id = c.company_id
                LEFT JOIN rcas r_prev ON r_prev.id = oh.previous_rca_id
                LEFT JOIN rcas r_new ON r_new.id = oh.new_rca_id
                {where_clause}
                ORDER BY oh.id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    @app.post("/api/demo/seed")
    def seed_demo_data() -> dict[str, Any]:
        now = utc_now_iso()
        with db_session(resolved_db) as conn:
            existing = conn.execute("SELECT COUNT(*) AS c FROM rcas").fetchone()["c"]
            if existing > 0:
                return {"status": "already_seeded"}

            cur1 = conn.execute(
                "INSERT INTO rcas (code, name, email, region, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                ("RCA-01", "João Mendes", "joao.mendes@lux.demo", "SP Capital", now),
            )
            rca1 = int(cur1.lastrowid)
            conn.execute(
                "INSERT INTO rca_phones (rca_id, phone_e164, verified_at) VALUES (?, ?, ?)",
                (rca1, "+5511988881111", now),
            )

            cur2 = conn.execute(
                "INSERT INTO rcas (code, name, email, region, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                ("RCA-02", "Ana Carolina Silva", "ana.silva@lux.demo", "RJ / ES", now),
            )
            rca2 = int(cur2.lastrowid)
            conn.execute(
                "INSERT INTO rca_phones (rca_id, phone_e164, verified_at) VALUES (?, ?, ?)",
                (rca2, "+5521988887777", now),
            )

            cur3 = conn.execute(
                "INSERT INTO rcas (code, name, email, region, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                ("RCA-03", "Marcos Oliveira", "marcos.oliveira@lux.demo", "Sul", now),
            )
            rca3 = int(cur3.lastrowid)
            conn.execute(
                "INSERT INTO rca_phones (rca_id, phone_e164, verified_at) VALUES (?, ?, ?)",
                (rca3, "+5541988883333", now),
            )

            conn.execute(
                "INSERT INTO legitimate_centrals (label, phone_e164, evidence_source, verified_at) VALUES (?, ?, ?, ?)",
                ("PABX Matriz Grupo Alfa", "+551130004000", "contrato_social_verificado", now),
            )

            demo_contacts = [
                ContactIngestItem(
                    company_name="Grupo Alfa Distribuidora Ltda",
                    company_cnpj="11.111.111/0001-11",
                    brand="MarcaPiloto",
                    contact_name="Maria Fernanda Costa",
                    email="maria.costa@grupoalfa.com.br",
                    role="Head de Compras",
                    phone="(11) 97777-2222",
                    rca_code="RCA-01",
                    source="crm_sync",
                    opt_in=True,
                    opt_in_source="portal_b2b",
                ),
                ContactIngestItem(
                    company_name="Beta Atacadista SA",
                    company_cnpj="22.222.222/0001-22",
                    brand="MarcaPiloto",
                    contact_name="Carlos Eduardo Rocha",
                    email="carlos@betaatacado.com.br",
                    role="Diretor Comercial",
                    phone="11977772222",
                    rca_code="RCA-02",
                    source="planilha_legado",
                    opt_in=False,
                ),
                ContactIngestItem(
                    company_name="Gama Varejo Regional",
                    company_cnpj="33.333.333/0001-33",
                    brand="MarcaPiloto",
                    contact_name="Roberto (Cadastro c/ Tel do RCA)",
                    role="Comprador",
                    phone="11988881111",
                    source="crm_sync",
                ),
                ContactIngestItem(
                    company_name="Delta Suprimentos",
                    company_cnpj="44.444.444/0001-44",
                    brand="MarcaPiloto",
                    contact_name="Cadastro Telefone Inválido",
                    phone="11999999999",
                    source="importacao_antiga",
                ),
                ContactIngestItem(
                    company_name="Grupo Alfa Distribuidora Ltda",
                    company_cnpj="11.111.111/0001-11",
                    brand="MarcaPiloto",
                    contact_name="Mesa Central Recepção Alfa",
                    role="Recepção Corporativa",
                    phone="1130004000",
                    rca_code="RCA-01",
                    source="crm_sync",
                    opt_in=True,
                    opt_in_source="contrato_corporativo",
                ),
                ContactIngestItem(
                    company_name="SulLog Comércio & Representações",
                    company_cnpj="55.555.555/0001-55",
                    brand="MarcaPiloto",
                    contact_name="Patrícia Almeida",
                    email="patricia@sullog.com.br",
                    role="Gerente de Suprimentos",
                    phone="(41) 99123-4567",
                    rca_code="RCA-03",
                    source="crm_sync",
                    opt_in=True,
                    opt_in_source="landing_page_campanha",
                ),
                ContactIngestItem(
                    company_name="Grupo Alfa Distribuidora Ltda",
                    company_cnpj="11.111.111/0001-11",
                    brand="MarcaPiloto",
                    contact_name="Renata Vasconcelos",
                    email="renata@grupoalfa.com.br",
                    role="Compradora Sênior",
                    phone="(11) 97555-4444",
                    rca_code="RCA-01",
                    source="crm_sync",
                    opt_in=True,
                    opt_in_source="portal_b2b",
                ),
            ]
            for item in demo_contacts:
                ingest_and_sanitize_contact(conn, item, actor="demo_seed")

            ingest_lead_idempotent(
                conn,
                LeadIngestRequest(
                    idempotency_key="demo-lead-001",
                    external_id="CRM-101",
                    brand="MarcaPiloto",
                    source="whatsapp_inbound",
                    name="Maria Fernanda Costa",
                    phone="11977772222",
                    message="Olá! Preciso de orçamento e preço para reposição de 500 unidades ainda essa semana.",
                    opt_in=True,
                ),
                actor="demo_seed",
            )

            ingest_lead_idempotent(
                conn,
                LeadIngestRequest(
                    idempotency_key="demo-lead-002",
                    external_id="CRM-102",
                    brand="MarcaPiloto",
                    source="site_form",
                    name="Lucas Andrade",
                    phone="21976543210",
                    message="Preciso falar com um atendente humano urgente sobre divergência contratual.",
                    opt_in=True,
                ),
                actor="demo_seed",
            )

            lead3 = ingest_lead_idempotent(
                conn,
                LeadIngestRequest(
                    idempotency_key="demo-lead-003",
                    external_id="CRM-103",
                    brand="MarcaPiloto",
                    source="campanha_b2b",
                    name="Patrícia Almeida",
                    phone="41991234567",
                    message="Quero fechar pedido do lote trimestral conforme cotação anterior.",
                    opt_in=True,
                ),
                actor="demo_seed",
            )
            send_whatsapp_message(
                conn,
                WhatsAppOutboundRequest(
                    lead_id=lead3["lead_id"],
                    category="UTILITY",
                    market="BR",
                    template_name="boas_vindas_sdr_v1",
                    body="Olá Patrícia! Recebemos sua solicitação do lote trimestral e acionamos o fechamento.",
                    within_24h_window=False,
                ),
                actor="sdr_ai_pilot",
            )
            record_sale_attribution(
                conn,
                SaleAttributionRequest(
                    lead_id=lead3["lead_id"],
                    relationship_rca_id=rca3,
                    opportunity_owner="sdr_ai_pilot",
                    sale_owner="mesa_fechamento_sul",
                    amount_brl=28500.0,
                    commission_rate=0.05,
                ),
                actor="demo_seed",
            )

            lead4 = ingest_lead_idempotent(
                conn,
                LeadIngestRequest(
                    idempotency_key="demo-lead-004",
                    external_id="CRM-104",
                    brand="MarcaPiloto",
                    source="whatsapp_inbound",
                    name="Renata Vasconcelos",
                    phone="11975554444",
                    message="Olá! Preciso de orçamento urgente para 250 caixas para entrega essa semana.",
                    opt_in=True,
                ),
                actor="demo_seed",
            )
            send_whatsapp_message(
                conn,
                WhatsAppOutboundRequest(
                    lead_id=lead4["lead_id"],
                    category="UTILITY",
                    market="BR",
                    template_name="boas_vindas_sdr_v1",
                    body="Olá Renata! Recebemos seu contato oficial na MarcaPiloto. Selecione uma opção abaixo para agilizarmos seu atendimento:",
                    within_24h_window=False,
                ),
                actor="sdr_ai_pilot",
            )

            return {"status": "seeded", "rcas": 3, "contacts": 7, "leads": 4}

    @app.get("/api/audit")
    def list_audit(
        request: Request,
        actor: str | None = Query(default=None),
        action: str | None = Query(default=None),
        entity_type: str | None = Query(default=None),
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        q: str | None = Query(default=None),
        limit: int = Query(default=100),
    ) -> list[dict[str, Any]]:
        role, _ = _extract_rbac(request)
        if role == "rca":
            return []

        clauses: list[str] = []
        params: list[Any] = []

        if actor:
            clauses.append("LOWER(actor) LIKE LOWER(?)")
            params.append(f"%{actor.strip()}%")
        if action:
            clauses.append("action = ?")
            params.append(action.strip())
        if entity_type:
            clauses.append("entity_type = ?")
            params.append(entity_type.strip())
        if date_from:
            clauses.append("created_at >= ?")
            params.append(date_from.strip())
        if date_to:
            dt_end = f"{date_to.strip()}T23:59:59" if len(date_to.strip()) == 10 else date_to.strip()
            clauses.append("created_at <= ?")
            params.append(dt_end)
        if q:
            clauses.append("(LOWER(details_json) LIKE LOWER(?) OR LOWER(action) LIKE LOWER(?) OR LOWER(actor) LIKE LOWER(?))")
            kw = f"%{q.strip()}%"
            params.extend([kw, kw, kw])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(min(max(limit, 1), 500))

        with db_session(resolved_db) as conn:
            rows = conn.execute(
                f"SELECT * FROM audit_log {where_sql} ORDER BY id DESC LIMIT ?",
                tuple(params),
            ).fetchall()
            return [dict(r) for r in rows]

    if os.environ.get("VERCEL") or os.environ.get("LUX_AUTO_SEED") == "1":
        init_db(resolved_db)
        seed_demo_data()

    return app


app = create_app()
