"""Idempotent SDR lead pipeline, SLA rescue & commission split, human handoff, and Handoff Dossier."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import sqlite3
from typing import Any

from lux.db import log_audit, utc_now_iso
from lux.models import ContactIngestItem, LeadIngestRequest, SaleAttributionRequest
from lux.sanitization import ingest_and_sanitize_contact, normalize_phone


HUMAN_HANDOFF_KEYWORDS = ("humano", "atendente", "reclamação", "reclamacao", "cancelar", "jurídico", "juridico")
QUALIFIED_KEYWORDS = ("orçamento", "orcamento", "comprar", "cotação", "cotacao", "pedido", "preço", "preco", "representante")
URGENCY_KEYWORDS = ("urgente", "hoje", "imediato", "essa semana", "prioridade", "amanhã", "amanha")

VOLUME_REGEX = re.compile(
    r"\b(\d+[\.,]?\d*\s*(?:unidades|un\.?|caixas|cx|lotes?|peças|pecas|itens|kits?|paletes?)|lote\s+trimestral|pedido\s+mensal)\b",
    re.IGNORECASE,
)


def _hash_payload(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _sla_deadline_iso(hours: int = 2) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


def _qualify_message(message: str | None) -> tuple[int, str, str | None]:
    """Return (score, notes, exception_reason)."""
    if not message:
        return 30, "Sem mensagem inicial; aguardando qualificação ativa.", None
    lower = message.lower()
    if any(kw in lower for kw in HUMAN_HANDOFF_KEYWORDS):
        return 0, f"Exceção detectada na mensagem: '{message}'", "customer_requested_human_or_exception"
    hits = [kw for kw in QUALIFIED_KEYWORDS if kw in lower]
    if hits:
        score = min(100, 60 + 15 * len(hits))
        return score, f"Intenção comercial detectada ({', '.join(hits)}).", None
    return 45, "Mensagem inicial genérica; seguir roteiro de qualificação.", None


def _select_active_rca_round_robin(conn: sqlite3.Connection) -> int | None:
    row = conn.execute(
        """
        SELECT r.id, COUNT(l.id) AS lead_count
        FROM rcas r
        LEFT JOIN leads l ON l.owner_rca_id = r.id
        WHERE r.active = 1
        GROUP BY r.id
        ORDER BY lead_count ASC, r.id ASC
        LIMIT 1
        """
    ).fetchone()
    return int(row["id"]) if row else None


def ingest_lead_idempotent(
    conn: sqlite3.Connection,
    req: LeadIngestRequest,
    actor: str = "sdr_pipeline",
) -> dict[str, Any]:
    """Process an incoming lead idempotently: validate -> deduplicate -> qualify -> distribute -> record."""
    payload_dict = req.model_dump()
    payload_hash = _hash_payload(payload_dict)

    existing_event = conn.execute(
        "SELECT payload_hash, response_json FROM idempotency_events WHERE idempotency_key = ?",
        (req.idempotency_key,),
    ).fetchone()

    if existing_event:
        if existing_event["payload_hash"] != payload_hash:
            raise ValueError(f"Idempotency key '{req.idempotency_key}' reused with different payload")
        cached = json.loads(existing_event["response_json"])
        cached["idempotent_replay"] = True
        return cached

    now = utc_now_iso()
    phone_e164, is_valid, validation_reason = normalize_phone(req.phone)

    company_id: int | None = None
    contact_id: int | None = None
    owner_rca_id: int | None = None
    sdr_assignee = "sdr_ai_pilot"
    status = "distributed"
    exception_reason: str | None = None

    score, qual_notes, msg_exception = _qualify_message(req.message)

    if not is_valid or phone_e164 is None:
        status = "exception_human_handoff"
        exception_reason = f"invalid_phone:{validation_reason}"
        sdr_assignee = "human_central_queue"
    elif msg_exception:
        status = "exception_human_handoff"
        exception_reason = msg_exception
        sdr_assignee = "human_central_queue"
    else:
        rca_phone = conn.execute("SELECT rca_id FROM rca_phones WHERE phone_e164 = ?", (phone_e164,)).fetchone()
        if rca_phone:
            status = "exception_human_handoff"
            exception_reason = "rca_phone_detected"
            sdr_assignee = "human_central_queue"
        else:
            matches = conn.execute(
                """
                SELECT DISTINCT c.id AS contact_id, c.company_id, c.owner_rca_id
                FROM contact_phones cp
                JOIN contacts c ON c.id = cp.contact_id
                WHERE cp.phone_e164 = ? AND cp.is_valid = 1
                """,
                (phone_e164,),
            ).fetchall()

            if len(matches) > 1:
                status = "exception_human_handoff"
                exception_reason = "ambiguous_existing_ownership"
                sdr_assignee = "human_central_queue"
            elif len(matches) == 1:
                contact_id = int(matches[0]["contact_id"])
                company_id = matches[0]["company_id"]
                owner_rca_id = matches[0]["owner_rca_id"]
                if owner_rca_id is None:
                    owner_rca_id = _select_active_rca_round_robin(conn)
            else:
                ingested = ingest_and_sanitize_contact(
                    conn,
                    ContactIngestItem(
                        company_name=f"Empresa Lead {req.name}",
                        company_cnpj=req.company_cnpj,
                        brand=req.brand,
                        contact_name=req.name,
                        phone=req.phone,
                        source=f"lead:{req.source}",
                        opt_in=req.opt_in,
                        opt_in_source=req.opt_in_source or req.source,
                    ),
                    actor=actor,
                )
                contact_id = ingested["contact_id"]
                company_id = ingested["company_id"]
                owner_rca_id = _select_active_rca_round_robin(conn)

            if status == "distributed" and score >= 60:
                status = "qualified_and_distributed"

    sla_deadline = _sla_deadline_iso(2) if owner_rca_id is not None else None

    cur = conn.execute(
        """
        INSERT INTO leads (
            external_id, brand, source, raw_name, raw_phone, phone_e164,
            company_id, contact_id, owner_rca_id, sdr_assignee, status,
            qualification_score, qualification_notes, exception_reason,
            sla_deadline_at, sla_breached, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
        """,
        (
            req.external_id,
            req.brand,
            req.source,
            req.name,
            req.phone,
            phone_e164,
            company_id,
            contact_id,
            owner_rca_id,
            sdr_assignee,
            status,
            score,
            qual_notes,
            exception_reason,
            sla_deadline,
            now,
            now,
        ),
    )
    lead_id = int(cur.lastrowid)

    if req.message and req.message.strip():
        conn.execute(
            """
            INSERT INTO whatsapp_messages (
                lead_id, contact_id, direction, category, market, template_name,
                body, cost_brl, within_24h_window, status, created_at
            )
            VALUES (?, ?, 'inbound', 'SERVICE', 'BR', NULL, ?, 0.0, 1, 'received', ?)
            """,
            (lead_id, contact_id, req.message.strip(), now),
        )

    response = {
        "lead_id": lead_id,
        "brand": req.brand,
        "status": status,
        "phone_e164": phone_e164,
        "company_id": company_id,
        "contact_id": contact_id,
        "owner_rca_id": owner_rca_id,
        "sdr_assignee": sdr_assignee,
        "qualification_score": score,
        "qualification_notes": qual_notes,
        "exception_reason": exception_reason,
        "sla_deadline_at": sla_deadline,
        "sla_breached": False,
        "idempotent_replay": False,
    }

    conn.execute(
        """
        INSERT INTO idempotency_events (idempotency_key, event_type, payload_hash, response_json, created_at)
        VALUES (?, 'lead_ingest', ?, ?, ?)
        """,
        (req.idempotency_key, payload_hash, json.dumps(response, ensure_ascii=False), now),
    )

    log_audit(
        conn,
        actor=actor,
        action="lead_processed",
        entity_type="lead",
        entity_id=lead_id,
        details=response,
    )

    return response


def trigger_lead_sla_breach(
    conn: sqlite3.Connection,
    lead_id: int,
    rescued_by: str = "central_resgate_sla",
    reason: str = "Prazo de resposta do RCA expirado (SLA Anti-Lead Esquecido)",
) -> dict[str, Any]:
    """Escalate an unanswered RCA lead to Central Attendance without erasing RCA wallet ownership."""
    lead = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
    if not lead:
        raise ValueError(f"Lead {lead_id} not found")
    if lead["status"] == "converted":
        raise ValueError("Lead já convertido em venda; não é possível acionar estouro de SLA")

    now = utc_now_iso()
    past_deadline = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
    exc_text = f"sla_expired:{reason}"

    conn.execute(
        """
        UPDATE leads
        SET sla_breached = 1, sla_rescued_by = ?, sla_deadline_at = ?,
            status = 'in_human_attendance', sdr_assignee = ?, exception_reason = ?, updated_at = ?
        WHERE id = ?
        """,
        (rescued_by, past_deadline, rescued_by, exc_text, now, lead_id),
    )

    log_audit(
        conn,
        actor=rescued_by,
        action="lead_sla_breach_rescued",
        entity_type="lead",
        entity_id=lead_id,
        details={
            "preserved_owner_rca_id": lead["owner_rca_id"],
            "rescued_by": rescued_by,
            "reason": reason,
            "recommended_split": "60% Carteira RCA / 40% Resgate Central",
        },
    )

    return {
        "lead_id": lead_id,
        "status": "in_human_attendance",
        "sla_breached": True,
        "sla_rescued_by": rescued_by,
        "preserved_owner_rca_id": lead["owner_rca_id"],
    }


def record_sale_attribution(
    conn: sqlite3.Connection,
    req: SaleAttributionRequest,
    actor: str = "commercial_ops",
) -> dict[str, Any]:
    """Record a sale preserving the 3 distinct roles and applying standard or SLA-shared commission split."""
    lead = conn.execute("SELECT * FROM leads WHERE id = ?", (req.lead_id,)).fetchone()
    if not lead:
        raise ValueError(f"Lead {req.lead_id} not found")

    rel_rca_id = req.relationship_rca_id if req.relationship_rca_id is not None else lead["owner_rca_id"]
    commission_brl = round(req.amount_brl * req.commission_rate, 2)

    is_sla_breached = int(lead["sla_breached"] or 0) == 1
    if req.split_mode == "auto":
        effective_split = "sla_shared_split" if is_sla_breached else "standard_100_rca"
    else:
        effective_split = req.split_mode

    if effective_split == "sla_shared_split":
        rca_pct = round(float(req.rca_share_pct), 1)
        rca_comm = round(commission_brl * (rca_pct / 100.0), 2)
        central_comm = round(commission_brl - rca_comm, 2)
    else:
        rca_pct = 100.0
        rca_comm = commission_brl
        central_comm = 0.0

    now = utc_now_iso()

    cur = conn.execute(
        """
        INSERT INTO sales_attributions (
            lead_id, company_id, relationship_rca_id, opportunity_owner,
            sale_owner, amount_brl, commission_rate, commission_brl,
            split_mode, rca_share_pct, rca_commission_brl, central_commission_brl, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            req.lead_id,
            lead["company_id"],
            rel_rca_id,
            req.opportunity_owner,
            req.sale_owner,
            req.amount_brl,
            req.commission_rate,
            commission_brl,
            effective_split,
            rca_pct,
            rca_comm,
            central_comm,
            now,
        ),
    )
    sale_id = int(cur.lastrowid)

    conn.execute(
        "UPDATE leads SET status = 'converted', updated_at = ? WHERE id = ?",
        (now, req.lead_id),
    )

    log_audit(
        conn,
        actor=actor,
        action="sale_attributed",
        entity_type="sales_attribution",
        entity_id=sale_id,
        details={
            "lead_id": req.lead_id,
            "relationship_rca_id": rel_rca_id,
            "opportunity_owner": req.opportunity_owner,
            "sale_owner": req.sale_owner,
            "amount_brl": req.amount_brl,
            "commission_brl": commission_brl,
            "split_mode": effective_split,
            "rca_commission_brl": rca_comm,
            "central_commission_brl": central_comm,
        },
    )

    return {
        "sale_id": sale_id,
        "lead_id": req.lead_id,
        "relationship_rca_id": rel_rca_id,
        "opportunity_owner": req.opportunity_owner,
        "sale_owner": req.sale_owner,
        "amount_brl": req.amount_brl,
        "commission_rate": req.commission_rate,
        "commission_brl": commission_brl,
        "split_mode": effective_split,
        "rca_share_pct": rca_pct,
        "rca_commission_brl": rca_comm,
        "central_commission_brl": central_comm,
    }


def receive_inbound_message(
    conn: sqlite3.Connection,
    lead_id: int,
    body: str,
    actor: str = "whatsapp_webhook",
) -> dict[str, Any]:
    """Record an inbound WhatsApp message on an existing lead and update qualification/handoff/opt-out."""
    lead = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
    if not lead:
        raise ValueError(f"Lead {lead_id} not found")

    text = body.strip()
    if not text:
        raise ValueError("Empty inbound message")

    now = utc_now_iso()
    contact_id = lead["contact_id"]

    cur = conn.execute(
        """
        INSERT INTO whatsapp_messages (
            lead_id, contact_id, direction, category, market, template_name,
            body, cost_brl, within_24h_window, status, created_at
        )
        VALUES (?, ?, 'inbound', 'SERVICE', 'BR', NULL, ?, 0.0, 1, 'received', ?)
        """,
        (lead_id, contact_id, text, now),
    )
    msg_id = int(cur.lastrowid)

    lower = text.lower()
    new_status = lead["status"]
    new_score = int(lead["qualification_score"])
    new_notes = lead["qualification_notes"] or ""
    new_exception = lead["exception_reason"]
    new_assignee = lead["sdr_assignee"]
    opted_out = False

    if lower in {"sair", "stop", "parar", "cancelar recebimento"} and contact_id:
        conn.execute("UPDATE contacts SET opt_out = 1, opt_out_at = ? WHERE id = ?", (now, contact_id))
        opted_out = True
        new_status = "exception_human_handoff"
        new_exception = "customer_opt_out_keyword"
        new_assignee = "human_central_queue"
    else:
        score_delta, notes, msg_exc = _qualify_message(text)
        if msg_exc:
            new_status = "exception_human_handoff"
            new_exception = msg_exc
            new_assignee = "human_central_queue"
            new_notes = notes
        elif score_delta > new_score:
            new_score = score_delta
            new_notes = notes
            if new_status == "distributed" and new_score >= 60:
                new_status = "qualified_and_distributed"

    conn.execute(
        """
        UPDATE leads
        SET status = ?, qualification_score = ?, qualification_notes = ?,
            exception_reason = ?, sdr_assignee = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_status, new_score, new_notes, new_exception, new_assignee, now, lead_id),
    )

    log_audit(
        conn,
        actor=actor,
        action="whatsapp_inbound_received",
        entity_type="whatsapp_message",
        entity_id=msg_id,
        details={"lead_id": lead_id, "status": new_status, "opted_out": opted_out},
    )

    return {
        "message_id": msg_id,
        "lead_id": lead_id,
        "status": new_status,
        "qualification_score": new_score,
        "opted_out": opted_out,
    }


def manage_lead_handoff(
    conn: sqlite3.Connection,
    lead_id: int,
    action: str,
    operator: str,
    note: str,
) -> dict[str, Any]:
    """Escalate, claim, or return a lead between AI SDR and human attendance."""
    lead = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
    if not lead:
        raise ValueError(f"Lead {lead_id} not found")

    now = utc_now_iso()
    if action == "escalate_to_human":
        status = "exception_human_handoff"
        assignee = "human_central_queue"
        exc_reason = f"manual_escalation:{note}"
    elif action == "claim_by_operator":
        status = "in_human_attendance"
        assignee = operator
        exc_reason = lead["exception_reason"]
    elif action == "return_to_sdr":
        status = "qualified_and_distributed" if int(lead["qualification_score"]) >= 60 else "distributed"
        assignee = "sdr_ai_pilot"
        exc_reason = None
    else:
        raise ValueError(f"Unsupported handoff action: {action}")

    conn.execute(
        """
        UPDATE leads
        SET status = ?, sdr_assignee = ?, exception_reason = ?, updated_at = ?
        WHERE id = ?
        """,
        (status, assignee, exc_reason, now, lead_id),
    )

    log_audit(
        conn,
        actor=operator,
        action=f"lead_handoff_{action}",
        entity_type="lead",
        entity_id=lead_id,
        details={"status": status, "sdr_assignee": assignee, "note": note},
    )

    return {"lead_id": lead_id, "status": status, "sdr_assignee": assignee, "exception_reason": exc_reason}


def build_handoff_dossier(conn: sqlite3.Connection, lead_id: int) -> dict[str, Any]:
    """Generate an executive Handoff Dossier extracting commercial context, ownership proof, and SLA rules."""
    lead = conn.execute(
        """
        SELECT
            l.*,
            comp.name AS company_name, comp.cnpj AS company_cnpj,
            c.name AS contact_name, c.role AS contact_role, c.opt_in, c.opt_out, c.opt_in_source,
            r.code AS rca_code, r.name AS rca_name, r.region AS rca_region
        FROM leads l
        LEFT JOIN companies comp ON comp.id = l.company_id
        LEFT JOIN contacts c ON c.id = l.contact_id
        LEFT JOIN rcas r ON r.id = l.owner_rca_id
        WHERE l.id = ?
        """,
        (lead_id,),
    ).fetchone()
    if not lead:
        raise ValueError(f"Lead {lead_id} not found")

    inbound_rows = conn.execute(
        "SELECT body, created_at FROM whatsapp_messages WHERE lead_id = ? AND direction = 'inbound' ORDER BY id ASC",
        (lead_id,),
    ).fetchall()
    combined_text = " | ".join(r["body"] for r in inbound_rows)

    vol_match = VOLUME_REGEX.search(combined_text)
    detected_volume = vol_match.group(1) if vol_match else "A confirmar com cliente"

    lower_all = combined_text.lower()
    detected_urgency = "Alta (Prioridade Imediata)" if any(k in lower_all for k in URGENCY_KEYWORDS) else "Normal"

    if int(lead["opt_out"] or 0) == 1:
        detected_intent = "Bloqueio Opt-Out Solicitado"
    elif any(k in lower_all for k in HUMAN_HANDOFF_KEYWORDS):
        detected_intent = "Atendimento Humano / Exceção Contratual"
    elif any(k in lower_all for k in QUALIFIED_KEYWORDS):
        detected_intent = "Cotação / Fechamento de Pedido"
    else:
        detected_intent = "Sondagem / Qualificação Inicial"

    ownership_proof = "Sem vínculo histórico anterior"
    if lead["contact_id"]:
        oh = conn.execute(
            "SELECT reason, decided_by, created_at FROM ownership_history WHERE contact_id = ? ORDER BY id DESC LIMIT 1",
            (lead["contact_id"],),
        ).fetchone()
        if oh:
            ownership_proof = f"Auditado por {oh['decided_by']} ({oh['reason']})"

    sla_breached = int(lead["sla_breached"] or 0) == 1
    if sla_breached:
        split_recommendation = "Split SLA Ativo: 60% Carteira RCA Original / 40% Resgate Central"
        next_step = "Concluir pedido pela Central Interna preservando vínculo de carteira do RCA."
    elif lead["status"] == "exception_human_handoff":
        split_recommendation = "100% Carteira RCA (ou conforme desfecho da revisão)"
        next_step = "Assumir atendimento humano, tratar exceção sem sobrescrever cadastro e registrar desfecho."
    elif lead["status"] == "converted":
        split_recommendation = "Venda já convertida e auditada"
        next_step = "Acompanhar faturamento/pós-venda no ERP/CRM."
    else:
        split_recommendation = "100% Carteira RCA Responsável"
        next_step = f"Encaminhar cotação ({detected_volume}) ao RCA {lead['rca_code'] or 'da região'} dentro da janela SLA."

    rca_label = f"{lead['rca_name']} ({lead['rca_code']})" if lead["rca_name"] else "Carteira em definição / Revisão"
    summary_text = (
        f"[DOSSIÊ LUX — LEAD #{lead['id']}]\n"
        f"• Cliente: {lead['raw_name']} ({lead['company_name'] or 'Empresa em validação'})\n"
        f"• Telefone: {lead['phone_e164'] or lead['raw_phone']} | Marca: {lead['brand']}\n"
        f"• Carteira Protegida: {rca_label} — {ownership_proof}\n"
        f"• Intenção: {detected_intent} | Volume extraído: {detected_volume} | Urgência: {detected_urgency}\n"
        f"• Regra de Comissão: {split_recommendation}\n"
        f"• Próxima Ação: {next_step}"
    )

    return {
        "lead_id": int(lead["id"]),
        "brand": lead["brand"],
        "status": lead["status"],
        "qualification_score": int(lead["qualification_score"]),
        "customer": {
            "name": lead["raw_name"],
            "company_name": lead["company_name"] or "Não identificada",
            "company_cnpj": lead["company_cnpj"],
            "phone": lead["phone_e164"] or lead["raw_phone"],
            "opt_in": bool(lead["opt_in"]),
            "opt_out": bool(lead["opt_out"]),
        },
        "wallet_governance": {
            "rca_label": rca_label,
            "ownership_proof": ownership_proof,
            "sla_breached": sla_breached,
            "sla_deadline_at": lead["sla_deadline_at"],
            "sla_rescued_by": lead["sla_rescued_by"],
            "split_recommendation": split_recommendation,
        },
        "extracted_context": {
            "intent": detected_intent,
            "volume": detected_volume,
            "urgency": detected_urgency,
            "last_inbound": inbound_rows[-1]["body"] if inbound_rows else None,
        },
        "exception_reason": lead["exception_reason"],
        "recommended_next_step": next_step,
        "summary_text": summary_text,
    }
