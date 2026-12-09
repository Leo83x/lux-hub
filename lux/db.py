"""SQLite persistence layer, safe migrations, and default seeds for Lux."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB_PATH = (
    Path("/tmp/lux.db")
    if os.environ.get("VERCEL")
    else Path(__file__).resolve().parent.parent / "lux.db"
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with row factory and foreign keys enabled."""
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: str | Path = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Context manager that commits on success and rolls back on exception."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    cnpj TEXT UNIQUE,
    brand TEXT NOT NULL DEFAULT 'default',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rcas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    email TEXT,
    region TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rca_phones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rca_id INTEGER NOT NULL REFERENCES rcas(id) ON DELETE CASCADE,
    phone_e164 TEXT NOT NULL UNIQUE,
    verified_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS legitimate_centrals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    label TEXT NOT NULL,
    phone_e164 TEXT NOT NULL UNIQUE,
    evidence_source TEXT NOT NULL,
    verified_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    email TEXT,
    role TEXT,
    owner_rca_id INTEGER REFERENCES rcas(id) ON DELETE SET NULL,
    ownership_status TEXT NOT NULL DEFAULT 'unassigned',
    opt_in INTEGER NOT NULL DEFAULT 0,
    opt_in_source TEXT,
    opt_in_at TEXT,
    opt_out INTEGER NOT NULL DEFAULT 0,
    opt_out_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contact_phones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    raw_phone TEXT NOT NULL,
    phone_e164 TEXT,
    is_valid INTEGER NOT NULL DEFAULT 0,
    validation_reason TEXT,
    classification TEXT NOT NULL DEFAULT 'pending',
    source TEXT NOT NULL,
    verified_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS verification_evidences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    evidence_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ownership_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    previous_rca_id INTEGER REFERENCES rcas(id) ON DELETE SET NULL,
    new_rca_id INTEGER REFERENCES rcas(id) ON DELETE SET NULL,
    reason TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    evidence_id INTEGER REFERENCES verification_evidences(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_type TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'pending',
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    resolution_action TEXT,
    resolution_note TEXT,
    resolved_by TEXT,
    resolved_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT,
    brand TEXT NOT NULL,
    source TEXT NOT NULL,
    raw_name TEXT NOT NULL,
    raw_phone TEXT NOT NULL,
    phone_e164 TEXT,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    owner_rca_id INTEGER REFERENCES rcas(id) ON DELETE SET NULL,
    sdr_assignee TEXT,
    status TEXT NOT NULL DEFAULT 'received',
    qualification_score INTEGER NOT NULL DEFAULT 0,
    qualification_notes TEXT,
    exception_reason TEXT,
    sla_deadline_at TEXT,
    sla_breached INTEGER NOT NULL DEFAULT 0,
    sla_rescued_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS idempotency_events (
    idempotency_key TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS whatsapp_pricing_table (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_cost_brl REAL NOT NULL,
    effective_from TEXT NOT NULL,
    UNIQUE(market, category)
);

CREATE TABLE IF NOT EXISTS whatsapp_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    brand TEXT NOT NULL DEFAULT 'MarcaPiloto',
    category TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'pt_BR',
    status TEXT NOT NULL DEFAULT 'APPROVED',
    body_text TEXT NOT NULL,
    quick_replies_json TEXT NOT NULL DEFAULT '[]',
    reclassification_warning TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS whatsapp_finops_config (
    market TEXT PRIMARY KEY,
    monthly_budget_brl REAL NOT NULL DEFAULT 1500.0,
    alert_threshold_pct INTEGER NOT NULL DEFAULT 80,
    enforce_hard_cap INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS whatsapp_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER REFERENCES leads(id) ON DELETE SET NULL,
    contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    direction TEXT NOT NULL,
    category TEXT NOT NULL,
    market TEXT NOT NULL,
    template_name TEXT,
    body TEXT NOT NULL,
    cost_brl REAL NOT NULL DEFAULT 0.0,
    within_24h_window INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sales_attributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    relationship_rca_id INTEGER REFERENCES rcas(id) ON DELETE SET NULL,
    opportunity_owner TEXT NOT NULL,
    sale_owner TEXT NOT NULL,
    amount_brl REAL NOT NULL,
    commission_rate REAL NOT NULL,
    commission_brl REAL NOT NULL,
    split_mode TEXT NOT NULL DEFAULT 'standard_100_rca',
    rca_share_pct REAL NOT NULL DEFAULT 100.0,
    rca_commission_brl REAL NOT NULL DEFAULT 0.0,
    central_commission_brl REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


DEFAULT_PRICING = [
    ("BR", "MARKETING", 0.34),
    ("BR", "UTILITY", 0.05),
    ("BR", "AUTHENTICATION", 0.18),
    ("BR", "SERVICE", 0.16),
]

DEFAULT_TEMPLATES = [
    (
        "boas_vindas_sdr_v1",
        "MarcaPiloto",
        "UTILITY",
        "Olá {{1}}! Recebemos seu contato oficial na {{2}}. Selecione uma opção abaixo para agilizarmos seu atendimento:",
        ["Solicitar Cotação", "Falar com Representante", "Suporte / 2ª Via"],
    ),
    (
        "qualificacao_marca_v1",
        "MarcaPiloto",
        "UTILITY",
        "Olá {{1}}! Para direcionarmos sua cotação na {{2}}, confirme a faixa estimada do pedido:",
        ["Até 100 unidades", "100 a 500 unidades", "Acima de 500 unidades"],
    ),
    (
        "retorno_atendimento_v1",
        "MarcaPiloto",
        "UTILITY",
        "Olá {{1}}, a equipe comercial atualizou o status da sua solicitação #{{2}}. Deseja prosseguir?",
        ["Confirmar Atendimento", "Falar com Atendente"],
    ),
    (
        "campanha_reposicao_b2b_v1",
        "MarcaPiloto",
        "MARKETING",
        "Olá {{1}}! Condições corporativas de reposição trimestral da {{2}} liberadas para sua praça.",
        ["Simular Pedido", "Falar com RCA", "SAIR"],
    ),
]


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, col_def: str) -> None:
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Initialize tables, run safe column migrations, and seed WhatsApp pricing/templates/FinOps."""
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)

        # Safe forward migrations for pre-existing local SQLite databases
        _ensure_column(conn, "leads", "sla_deadline_at", "TEXT")
        _ensure_column(conn, "leads", "sla_breached", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "leads", "sla_rescued_by", "TEXT")

        _ensure_column(conn, "sales_attributions", "split_mode", "TEXT NOT NULL DEFAULT 'standard_100_rca'")
        _ensure_column(conn, "sales_attributions", "rca_share_pct", "REAL NOT NULL DEFAULT 100.0")
        _ensure_column(conn, "sales_attributions", "rca_commission_brl", "REAL NOT NULL DEFAULT 0.0")
        _ensure_column(conn, "sales_attributions", "central_commission_brl", "REAL NOT NULL DEFAULT 0.0")

        conn.execute(
            """
            UPDATE sales_attributions
            SET rca_commission_brl = commission_brl
            WHERE rca_commission_brl = 0 AND central_commission_brl = 0 AND commission_brl > 0
            """
        )

        now = utc_now_iso()
        for market, category, cost in DEFAULT_PRICING:
            conn.execute(
                """
                INSERT OR IGNORE INTO whatsapp_pricing_table (market, category, unit_cost_brl, effective_from)
                VALUES (?, ?, ?, ?)
                """,
                (market, category, cost, now),
            )

        for name, brand, cat, body, replies in DEFAULT_TEMPLATES:
            conn.execute(
                """
                INSERT OR IGNORE INTO whatsapp_templates (
                    name, brand, category, language, status, body_text, quick_replies_json, created_at
                )
                VALUES (?, ?, ?, 'pt_BR', 'APPROVED', ?, ?, ?)
                """,
                (name, brand, cat, body, json.dumps(replies, ensure_ascii=False), now),
            )

        conn.execute(
            """
            INSERT OR IGNORE INTO whatsapp_finops_config (
                market, monthly_budget_brl, alert_threshold_pct, enforce_hard_cap, updated_at
            )
            VALUES ('BR', 1500.0, 80, 1, ?)
            """,
            (now,),
        )


def log_audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: int | None,
    details: dict[str, Any],
) -> None:
    """Append an immutable entry to audit_log."""
    conn.execute(
        """
        INSERT INTO audit_log (actor, action, entity_type, entity_id, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (actor, action, entity_type, entity_id, json.dumps(details, ensure_ascii=False), utc_now_iso()),
    )
