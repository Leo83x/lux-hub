"""Deterministic data sanitization engine and human review queue for Lux."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from lux.db import log_audit, utc_now_iso
from lux.models import ContactIngestItem, ReviewResolution


def normalize_phone(raw_phone: str) -> tuple[str | None, bool, str]:
    """Normalize a phone number to E.164 (defaulting to BR +55) and validate it.

    Returns (phone_e164, is_valid, reason).
    """
    cleaned = raw_phone.strip()
    if not cleaned:
        return None, False, "empty_phone"

    has_plus = cleaned.startswith("+")
    digits = re.sub(r"\D", "", cleaned)

    if not digits:
        return None, False, "no_digits"

    # Reject all-identical digits (e.g. 11999999999 or 0000000000)
    if len(set(digits)) == 1:
        return None, False, "repeated_digits"

    # Reject obvious sequential test patterns
    if digits in {"1234567890", "12345678901", "0123456789", "5511999999999"}:
        return None, False, "sequential_or_dummy_digits"

    # International explicit E.164 (non-BR)
    if has_plus and not digits.startswith("55"):
        if 8 <= len(digits) <= 15:
            return f"+{digits}", True, "valid_international_e164"
        return None, False, "invalid_international_length"

    # Brazilian number handling
    local_digits = digits[2:] if digits.startswith("55") and len(digits) in (12, 13) else digits

    if len(local_digits) not in (10, 11):
        return None, False, f"invalid_br_length_{len(local_digits)}"

    ddd = int(local_digits[:2])
    if ddd < 11 or ddd > 99:
        return None, False, f"invalid_ddd_{ddd}"

    subscriber = local_digits[2:]
    if len(set(subscriber)) == 1:
        return None, False, "repeated_subscriber_digits"

    # 11-digit BR mobile must start with 9
    if len(local_digits) == 11 and subscriber[0] != "9":
        return None, False, "mobile_missing_leading_9"

    return f"+55{local_digits}", True, "valid_br_e164"


def _create_evidence(
    conn: sqlite3.Connection,
    entity_type: str,
    entity_id: int,
    source: str,
    evidence_type: str,
    payload: dict[str, Any],
) -> int:
    now = utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO verification_evidences (entity_type, entity_id, source, evidence_type, payload_json, verified_at, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (entity_type, entity_id, source, evidence_type, json.dumps(payload, ensure_ascii=False), now, now),
    )
    return int(cur.lastrowid)


def _enqueue_review(
    conn: sqlite3.Connection,
    case_type: str,
    severity: str,
    summary: str,
    payload: dict[str, Any],
) -> int:
    cur = conn.execute(
        """
        INSERT INTO review_queue (case_type, severity, status, summary, payload_json, created_at)
        VALUES (?, ?, 'pending', ?, ?, ?)
        """,
        (case_type, severity, summary, json.dumps(payload, ensure_ascii=False), utc_now_iso()),
    )
    return int(cur.lastrowid)


def _get_or_create_company(conn: sqlite3.Connection, name: str, cnpj: str | None, brand: str) -> int:
    clean_cnpj = re.sub(r"\D", "", cnpj) if cnpj else None
    if clean_cnpj:
        row = conn.execute("SELECT id FROM companies WHERE cnpj = ?", (clean_cnpj,)).fetchone()
        if row:
            return int(row["id"])
    row = conn.execute(
        "SELECT id FROM companies WHERE LOWER(name) = LOWER(?) AND brand = ?",
        (name.strip(), brand),
    ).fetchone()
    if row:
        return int(row["id"])

    cur = conn.execute(
        "INSERT INTO companies (name, cnpj, brand, created_at) VALUES (?, ?, ?, ?)",
        (name.strip(), clean_cnpj, brand, utc_now_iso()),
    )
    return int(cur.lastrowid)


def ingest_and_sanitize_contact(
    conn: sqlite3.Connection,
    item: ContactIngestItem,
    actor: str = "sanitization_engine",
) -> dict[str, Any]:
    """Ingest a contact record, normalize & classify its phone, and route ambiguities to review_queue."""
    now = utc_now_iso()
    company_id = _get_or_create_company(conn, item.company_name, item.company_cnpj, item.brand)

    owner_rca_id: int | None = None
    ownership_status = "unassigned"
    if item.rca_code:
        rca_row = conn.execute("SELECT id FROM rcas WHERE code = ? AND active = 1", (item.rca_code,)).fetchone()
        if rca_row:
            owner_rca_id = int(rca_row["id"])
            ownership_status = "assigned"

    cur = conn.execute(
        """
        INSERT INTO contacts (
            company_id, name, email, role, owner_rca_id, ownership_status,
            opt_in, opt_in_source, opt_in_at, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            company_id,
            item.contact_name.strip(),
            item.email,
            item.role,
            owner_rca_id,
            ownership_status,
            1 if item.opt_in else 0,
            item.opt_in_source,
            now if item.opt_in else None,
            now,
        ),
    )
    contact_id = int(cur.lastrowid)

    evidence_id = _create_evidence(
        conn,
        entity_type="contact",
        entity_id=contact_id,
        source=item.source,
        evidence_type="ingestion_record",
        payload=item.model_dump(),
    )

    if owner_rca_id is not None:
        conn.execute(
            """
            INSERT INTO ownership_history (contact_id, previous_rca_id, new_rca_id, reason, decided_by, evidence_id, created_at)
            VALUES (?, NULL, ?, ?, ?, ?, ?)
            """,
            (contact_id, owner_rca_id, "initial_import_rca_code", actor, evidence_id, now),
        )

    phone_e164, is_valid, validation_reason = normalize_phone(item.phone)
    classification = "valid_unique"
    review_id: int | None = None

    if not is_valid or phone_e164 is None:
        classification = "invalid"
        review_id = _enqueue_review(
            conn,
            case_type="invalid_phone",
            severity="low",
            summary=f"Telefone inválido ({item.phone}) para contato {item.contact_name}",
            payload={
                "contact_id": contact_id,
                "company_id": company_id,
                "raw_phone": item.phone,
                "reason": validation_reason,
            },
        )
    else:
        # 1. Check if phone belongs to an RCA
        rca_phone_row = conn.execute(
            """
            SELECT rp.rca_id, r.code, r.name
            FROM rca_phones rp
            JOIN rcas r ON r.id = rp.rca_id
            WHERE rp.phone_e164 = ?
            """,
            (phone_e164,),
        ).fetchone()

        if rca_phone_row:
            classification = "rca_phone"
            review_id = _enqueue_review(
                conn,
                case_type="rca_phone_collision",
                severity="high",
                summary=f"Telefone {phone_e164} pertence ao RCA {rca_phone_row['name']} ({rca_phone_row['code']})",
                payload={
                    "contact_id": contact_id,
                    "company_id": company_id,
                    "phone_e164": phone_e164,
                    "matched_rca_id": rca_phone_row["rca_id"],
                    "matched_rca_code": rca_phone_row["code"],
                },
            )
        else:
            # 2. Check if phone is a verified legitimate central
            central_row = conn.execute(
                "SELECT id, label, company_id FROM legitimate_centrals WHERE phone_e164 = ?",
                (phone_e164,),
            ).fetchone()
            if central_row:
                classification = "legitimate_central"
            else:
                # 3. Check for existing contact_phones with same E.164
                existing_rows = conn.execute(
                    """
                    SELECT cp.id, cp.contact_id, c.company_id, c.name AS contact_name, c.owner_rca_id, comp.name AS company_name
                    FROM contact_phones cp
                    JOIN contacts c ON c.id = cp.contact_id
                    LEFT JOIN companies comp ON comp.id = c.company_id
                    WHERE cp.phone_e164 = ? AND cp.contact_id != ?
                    """,
                    (phone_e164, contact_id),
                ).fetchall()

                if existing_rows:
                    same_company = any(int(r["company_id"]) == company_id for r in existing_rows if r["company_id"] is not None)
                    if same_company:
                        classification = "duplicate_same_company"
                        review_id = _enqueue_review(
                            conn,
                            case_type="duplicate_contact",
                            severity="medium",
                            summary=f"Telefone duplicado {phone_e164} na mesma empresa ({item.company_name})",
                            payload={
                                "new_contact_id": contact_id,
                                "company_id": company_id,
                                "phone_e164": phone_e164,
                                "existing_matches": [dict(r) for r in existing_rows],
                            },
                        )
                    else:
                        classification = "ambiguous_shared_phone"
                        review_id = _enqueue_review(
                            conn,
                            case_type="ambiguous_phone_conflict",
                            severity="high",
                            summary=f"Telefone {phone_e164} compartilhado entre empresas distintas",
                            payload={
                                "new_contact_id": contact_id,
                                "new_company_id": company_id,
                                "new_company_name": item.company_name,
                                "phone_e164": phone_e164,
                                "existing_matches": [dict(r) for r in existing_rows],
                            },
                        )

    conn.execute(
        """
        INSERT INTO contact_phones (
            contact_id, raw_phone, phone_e164, is_valid, validation_reason,
            classification, source, verified_at, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            contact_id,
            item.phone,
            phone_e164,
            1 if is_valid else 0,
            validation_reason,
            classification,
            item.source,
            now if is_valid else None,
            now,
        ),
    )

    log_audit(
        conn,
        actor=actor,
        action="contact_sanitized",
        entity_type="contact",
        entity_id=contact_id,
        details={
            "classification": classification,
            "phone_e164": phone_e164,
            "review_id": review_id,
        },
    )

    return {
        "contact_id": contact_id,
        "company_id": company_id,
        "phone_e164": phone_e164,
        "is_valid": is_valid,
        "classification": classification,
        "review_id": review_id,
        "owner_rca_id": owner_rca_id,
    }


def resolve_review_case(
    conn: sqlite3.Connection,
    review_id: int,
    resolution: ReviewResolution,
) -> dict[str, Any]:
    """Resolve a pending human review case and preserve full audit trail."""
    row = conn.execute("SELECT * FROM review_queue WHERE id = ?", (review_id,)).fetchone()
    if not row:
        raise ValueError(f"Review case {review_id} not found")
    if row["status"] != "pending":
        raise ValueError(f"Review case {review_id} is already {row['status']}")

    now = utc_now_iso()
    payload = json.loads(row["payload_json"])
    action = resolution.resolution_action

    if action == "mark_shared_central":
        phone_e164 = payload.get("phone_e164")
        if phone_e164:
            conn.execute(
                """
                INSERT OR IGNORE INTO legitimate_centrals (company_id, label, phone_e164, evidence_source, verified_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    payload.get("company_id") or payload.get("new_company_id"),
                    f"Central verificada ({resolution.resolved_by})",
                    phone_e164,
                    f"human_review:{review_id}",
                    now,
                ),
            )
            conn.execute(
                "UPDATE contact_phones SET classification = 'legitimate_central', verified_at = ? WHERE phone_e164 = ?",
                (now, phone_e164),
            )

    elif action == "mark_invalid_phone":
        contact_id = payload.get("contact_id") or payload.get("new_contact_id")
        if contact_id:
            conn.execute(
                "UPDATE contact_phones SET is_valid = 0, classification = 'invalid' WHERE contact_id = ?",
                (contact_id,),
            )

    elif action == "assign_rca":
        if not resolution.target_rca_id:
            raise ValueError("target_rca_id is required for assign_rca")
        contact_id = resolution.target_contact_id or payload.get("contact_id") or payload.get("new_contact_id")
        if not contact_id:
            raise ValueError("No contact_id found in review payload")
        c_row = conn.execute("SELECT owner_rca_id FROM contacts WHERE id = ?", (contact_id,)).fetchone()
        prev_rca = c_row["owner_rca_id"] if c_row else None
        ev_id = _create_evidence(
            conn,
            entity_type="contact",
            entity_id=int(contact_id),
            source=f"human_review:{review_id}",
            evidence_type="manual_rca_assignment",
            payload={"resolved_by": resolution.resolved_by, "note": resolution.resolution_note},
        )
        conn.execute(
            "UPDATE contacts SET owner_rca_id = ?, ownership_status = 'assigned' WHERE id = ?",
            (resolution.target_rca_id, contact_id),
        )
        conn.execute(
            """
            INSERT INTO ownership_history (contact_id, previous_rca_id, new_rca_id, reason, decided_by, evidence_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (contact_id, prev_rca, resolution.target_rca_id, resolution.resolution_note, resolution.resolved_by, ev_id, now),
        )

    conn.execute(
        """
        UPDATE review_queue
        SET status = 'resolved', resolution_action = ?, resolution_note = ?, resolved_by = ?, resolved_at = ?
        WHERE id = ?
        """,
        (action, resolution.resolution_note, resolution.resolved_by, now, review_id),
    )

    log_audit(
        conn,
        actor=resolution.resolved_by,
        action="review_resolved",
        entity_type="review_queue",
        entity_id=review_id,
        details={"resolution_action": action, "note": resolution.resolution_note},
    )

    return {"review_id": review_id, "status": "resolved", "resolution_action": action}
