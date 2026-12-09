"""WhatsApp Business Official API compliance, FinOps budget cap, template catalog, and cost calculation."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from lux.db import log_audit, utc_now_iso
from lux.models import WhatsAppBudgetUpdate, WhatsAppOutboundRequest, WhatsAppTemplateCreate


APPROVED_TEMPLATES = {
    "boas_vindas_sdr_v1",
    "qualificacao_marca_v1",
    "retorno_atendimento_v1",
    "campanha_reposicao_b2b_v1",
}

PROMO_RISK_KEYWORDS = (
    "desconto",
    "promoção",
    "promocao",
    "oferta",
    "imperdível",
    "imperdivel",
    "cupom",
    "grátis",
    "gratis",
    "compre agora",
    "black friday",
    "liquidação",
    "liquidacao",
)


def _get_approved_template_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM whatsapp_templates WHERE status = 'APPROVED'").fetchall()
    db_names = {str(r["name"]) for r in rows}
    return db_names | APPROVED_TEMPLATES


def calculate_whatsapp_cost(conn: sqlite3.Connection, market: str, category: str) -> float:
    """Return unit cost in BRL from whatsapp_pricing_table for the given market & category.

    Note: Per business policy, we never assume zero cost solely for being inside the 24h window.
    """
    row = conn.execute(
        "SELECT unit_cost_brl FROM whatsapp_pricing_table WHERE market = ? AND category = ?",
        (market.upper(), category.upper()),
    ).fetchone()
    if not row:
        raise ValueError(f"No WhatsApp pricing configured for market={market}, category={category}")
    return float(row["unit_cost_brl"])


def register_opt_out(conn: sqlite3.Connection, contact_id: int, reason: str, actor: str = "whatsapp_webhook") -> dict[str, Any]:
    """Immediately block future outbound WhatsApp messages for a contact."""
    row = conn.execute("SELECT id FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    if not row:
        raise ValueError(f"Contact {contact_id} not found")

    now = utc_now_iso()
    conn.execute(
        "UPDATE contacts SET opt_out = 1, opt_out_at = ? WHERE id = ?",
        (now, contact_id),
    )
    log_audit(
        conn,
        actor=actor,
        action="whatsapp_opt_out",
        entity_type="contact",
        entity_id=contact_id,
        details={"reason": reason},
    )
    return {"contact_id": contact_id, "opt_out": True, "opt_out_at": now}


def send_whatsapp_message(
    conn: sqlite3.Connection,
    req: WhatsAppOutboundRequest,
    actor: str = "sdr_bot",
) -> dict[str, Any]:
    """Validate opt-in/opt-out, approved template, FinOps budget cap, compute cost, and record message."""
    lead = conn.execute("SELECT * FROM leads WHERE id = ?", (req.lead_id,)).fetchone()
    if not lead:
        raise ValueError(f"Lead {req.lead_id} not found")

    contact_id = lead["contact_id"]
    if not contact_id:
        raise ValueError("Lead has no linked contact; cannot send WhatsApp without opt-in record")

    contact = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    if not contact:
        raise ValueError(f"Contact {contact_id} not found")

    if int(contact["opt_out"]) == 1:
        raise PermissionError("Blocked: contact has opted out of WhatsApp communications")

    if int(contact["opt_in"]) != 1:
        raise PermissionError("Blocked: contact does not have explicit WhatsApp opt-in")

    approved_names = _get_approved_template_names(conn)

    # Initiating conversation (outside 24h window) or marketing requires an approved template
    if not req.within_24h_window or req.category == "MARKETING":
        if not req.template_name or req.template_name not in approved_names:
            raise PermissionError(
                f"Blocked: approved template required (got={req.template_name}, allowed={sorted(approved_names)})"
            )

    cost_brl = calculate_whatsapp_cost(conn, req.market, req.category)

    # FinOps monthly budget hard-cap check
    budget_cfg = conn.execute(
        "SELECT monthly_budget_brl, enforce_hard_cap FROM whatsapp_finops_config WHERE market = ?",
        (req.market.upper(),),
    ).fetchone()
    if budget_cfg and int(budget_cfg["enforce_hard_cap"]) == 1:
        current_spend = float(
            conn.execute(
                "SELECT COALESCE(SUM(cost_brl), 0) AS s FROM whatsapp_messages WHERE market = ?",
                (req.market.upper(),),
            ).fetchone()["s"]
        )
        if round(current_spend + cost_brl, 4) > float(budget_cfg["monthly_budget_brl"]):
            raise PermissionError(
                f"Blocked by FinOps Cap: orçamento mensal de R$ {budget_cfg['monthly_budget_brl']:.2f} atingido."
            )

    now = utc_now_iso()

    cur = conn.execute(
        """
        INSERT INTO whatsapp_messages (
            lead_id, contact_id, direction, category, market, template_name,
            body, cost_brl, within_24h_window, status, created_at
        )
        VALUES (?, ?, 'outbound', ?, ?, ?, ?, ?, ?, 'sent', ?)
        """,
        (
            req.lead_id,
            contact_id,
            req.category,
            req.market.upper(),
            req.template_name,
            req.body,
            cost_brl,
            1 if req.within_24h_window else 0,
            now,
        ),
    )
    msg_id = int(cur.lastrowid)

    log_audit(
        conn,
        actor=actor,
        action="whatsapp_outbound_sent",
        entity_type="whatsapp_message",
        entity_id=msg_id,
        details={
            "lead_id": req.lead_id,
            "contact_id": contact_id,
            "category": req.category,
            "market": req.market.upper(),
            "within_24h_window": req.within_24h_window,
            "cost_brl": cost_brl,
            "template_name": req.template_name,
        },
    )

    return {
        "message_id": msg_id,
        "lead_id": req.lead_id,
        "contact_id": contact_id,
        "category": req.category,
        "market": req.market.upper(),
        "cost_brl": cost_brl,
        "status": "sent",
    }


def create_whatsapp_template(
    conn: sqlite3.Connection,
    req: WhatsAppTemplateCreate,
    actor: str = "finops_admin",
) -> dict[str, Any]:
    """Homologate a corporate WhatsApp template and detect Meta UTILITY->MARKETING reclassification risks."""
    slug = re.sub(r"[^a-z0-9_]+", "_", req.name.strip().lower()).strip("_")
    if len(slug) < 3:
        raise ValueError("Template name must have at least 3 alphanumeric characters")

    lower_body = req.body_text.lower()
    promo_hits = [kw for kw in PROMO_RISK_KEYWORDS if kw in lower_body]
    warning: str | None = None
    if req.category == "UTILITY" and promo_hits:
        warning = (
            f"Risco Meta: termos promocionais ({', '.join(promo_hits)}) detectados em UTILITY; "
            "a Meta pode reclassificar automaticamente para MARKETING (custo ~6,8x maior)."
        )

    now = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO whatsapp_templates (
            name, brand, category, language, status, body_text, quick_replies_json, reclassification_warning, created_at
        )
        VALUES (?, ?, ?, 'pt_BR', 'APPROVED', ?, ?, ?, ?)
        """,
        (
            slug,
            req.brand.strip() or "MarcaPiloto",
            req.category,
            req.body_text.strip(),
            json.dumps([q.strip() for q in req.quick_replies if q.strip()], ensure_ascii=False),
            warning,
            now,
        ),
    )
    tpl_id = int(cur.lastrowid)

    log_audit(
        conn,
        actor=actor,
        action="whatsapp_template_created",
        entity_type="whatsapp_template",
        entity_id=tpl_id,
        details={"name": slug, "category": req.category, "reclassification_warning": warning},
    )
    return {
        "template_id": tpl_id,
        "name": slug,
        "category": req.category,
        "status": "APPROVED",
        "reclassification_warning": warning,
    }


def update_whatsapp_budget(
    conn: sqlite3.Connection,
    req: WhatsAppBudgetUpdate,
    actor: str = "finops_admin",
) -> dict[str, Any]:
    """Update monthly FinOps cap and alert threshold for WhatsApp Business."""
    now = utc_now_iso()
    market = req.market.upper()
    conn.execute(
        """
        INSERT INTO whatsapp_finops_config (market, monthly_budget_brl, alert_threshold_pct, enforce_hard_cap, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(market) DO UPDATE SET
            monthly_budget_brl = excluded.monthly_budget_brl,
            alert_threshold_pct = excluded.alert_threshold_pct,
            enforce_hard_cap = excluded.enforce_hard_cap,
            updated_at = excluded.updated_at
        """,
        (market, req.monthly_budget_brl, req.alert_threshold_pct, 1 if req.enforce_hard_cap else 0, now),
    )
    log_audit(
        conn,
        actor=actor,
        action="whatsapp_budget_updated",
        entity_type="whatsapp_finops",
        entity_id=None,
        details=req.model_dump(),
    )
    return {"market": market, "monthly_budget_brl": req.monthly_budget_brl, "enforce_hard_cap": req.enforce_hard_cap}


def get_whatsapp_finops_summary(conn: sqlite3.Connection, market: str = "BR") -> dict[str, Any]:
    """Build complete FinOps analytics, template catalog with costs, and ROI metrics."""
    mkt = market.upper()
    pricing_rows = conn.execute(
        "SELECT category, unit_cost_brl, effective_from FROM whatsapp_pricing_table WHERE market = ? ORDER BY unit_cost_brl ASC",
        (mkt,),
    ).fetchall()
    pricing_map = {r["category"]: float(r["unit_cost_brl"]) for r in pricing_rows}

    cfg = conn.execute("SELECT * FROM whatsapp_finops_config WHERE market = ?", (mkt,)).fetchone()
    budget_brl = float(cfg["monthly_budget_brl"]) if cfg else 1500.0
    threshold_pct = int(cfg["alert_threshold_pct"]) if cfg else 80
    enforce_cap = bool(cfg["enforce_hard_cap"]) if cfg else True

    spend_total = float(
        conn.execute(
            "SELECT COALESCE(SUM(cost_brl), 0) AS s FROM whatsapp_messages WHERE market = ? AND direction = 'outbound'",
            (mkt,),
        ).fetchone()["s"]
    )
    outbound_count = int(
        conn.execute(
            "SELECT COUNT(*) AS c FROM whatsapp_messages WHERE market = ? AND direction = 'outbound'",
            (mkt,),
        ).fetchone()["c"]
    )

    by_category = conn.execute(
        """
        SELECT category, COUNT(*) AS message_count, ROUND(COALESCE(SUM(cost_brl), 0), 2) AS total_cost_brl
        FROM whatsapp_messages
        WHERE market = ? AND direction = 'outbound'
        GROUP BY category
        ORDER BY total_cost_brl DESC
        """,
        (mkt,),
    ).fetchall()

    tpl_rows = conn.execute(
        """
        SELECT
            wt.*,
            (SELECT COUNT(*) FROM whatsapp_messages wm WHERE wm.template_name = wt.name) AS sent_count,
            (SELECT ROUND(COALESCE(SUM(wm.cost_brl), 0), 2) FROM whatsapp_messages wm WHERE wm.template_name = wt.name) AS total_cost_brl
        FROM whatsapp_templates wt
        ORDER BY wt.id ASC
        """
    ).fetchall()

    templates: list[dict[str, Any]] = []
    for r in tpl_rows:
        d = dict(r)
        try:
            d["quick_replies"] = json.loads(d.get("quick_replies_json") or "[]")
        except Exception:
            d["quick_replies"] = []
        d["unit_cost_brl"] = pricing_map.get(d["category"], 0.0)
        templates.append(d)

    qualified_leads = int(
        conn.execute(
            "SELECT COUNT(*) AS c FROM leads WHERE qualification_score >= 60 OR status IN ('qualified_and_distributed', 'converted')"
        ).fetchone()["c"]
    )
    sales_total = float(
        conn.execute("SELECT COALESCE(SUM(amount_brl), 0) AS s FROM sales_attributions").fetchone()["s"]
    )

    cost_per_qual = round(spend_total / qualified_leads, 2) if qualified_leads > 0 else 0.0
    roi_mult = round(sales_total / spend_total, 1) if spend_total > 0 else 0.0
    usage_pct = round((spend_total / budget_brl) * 100, 1) if budget_brl > 0 else 0.0

    return {
        "market": mkt,
        "pricing_table": [dict(r) for r in pricing_rows],
        "budget": {
            "monthly_budget_brl": round(budget_brl, 2),
            "current_spend_brl": round(spend_total, 2),
            "remaining_brl": round(max(0.0, budget_brl - spend_total), 2),
            "usage_pct": usage_pct,
            "alert_threshold_pct": threshold_pct,
            "enforce_hard_cap": enforce_cap,
            "is_over_threshold": usage_pct >= threshold_pct,
        },
        "metrics": {
            "outbound_messages": outbound_count,
            "qualified_leads": qualified_leads,
            "cost_per_qualified_lead_brl": cost_per_qual,
            "attributed_sales_brl": round(sales_total, 2),
            "roi_multiplier": roi_mult,
        },
        "by_category": [dict(r) for r in by_category],
        "templates": templates,
    }
