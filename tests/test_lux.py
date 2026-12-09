"""Automated tests for Lux domain logic (sanitization, review queue, SDR idempotency, WhatsApp, sales)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException
from starlette.requests import Request

from lux.app import create_app
from lux.connectors import CSVConnector
from lux.db import db_session, init_db, utc_now_iso
from lux.models import (
    ContactAssignRCARequest,
    ContactIngestItem,
    LeadIngestRequest,
    LeadSLABreachRequest,
    ReviewResolution,
    SaleAttributionRequest,
    WhatsAppBudgetUpdate,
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


class LuxDomainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_lux.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_phone_normalization(self) -> None:
        self.assertEqual(normalize_phone("(11) 98765-4321"), ("+5511987654321", True, "valid_br_e164"))
        self.assertEqual(normalize_phone("1130004000"), ("+551130004000", True, "valid_br_e164"))
        self.assertEqual(normalize_phone("11999999999")[1], False)
        self.assertEqual(normalize_phone("0000000000")[1], False)
        self.assertEqual(normalize_phone("+14155552671"), ("+14155552671", True, "valid_international_e164"))

    def test_sanitization_detects_rca_phone_ambiguous_conflict_and_central(self) -> None:
        with db_session(self.db_path) as conn:
            now = utc_now_iso()
            cur = conn.execute(
                "INSERT INTO rcas (code, name, region, active, created_at) VALUES (?, ?, ?, 1, ?)",
                ("RCA-01", "João Representante", "SP", now),
            )
            rca_id = int(cur.lastrowid)
            conn.execute(
                "INSERT INTO rca_phones (rca_id, phone_e164, verified_at) VALUES (?, ?, ?)",
                (rca_id, "+5511988881111", now),
            )
            conn.execute(
                "INSERT INTO legitimate_centrals (label, phone_e164, evidence_source, verified_at) VALUES (?, ?, ?, ?)",
                ("Central Matriz Alfa", "+551130004000", "contrato_social", now),
            )

            items = [
                ContactIngestItem(
                    company_name="Empresa Alfa",
                    company_cnpj="11.111.111/0001-11",
                    contact_name="Maria Compradora",
                    phone="(11) 97777-2222",
                    rca_code="RCA-01",
                    opt_in=True,
                    opt_in_source="formulario_site",
                ),
                ContactIngestItem(
                    company_name="Empresa Beta",
                    company_cnpj="22.222.222/0001-22",
                    contact_name="Carlos Conflito",
                    phone="11977772222",
                ),
                ContactIngestItem(
                    company_name="Empresa Gama",
                    company_cnpj="33.333.333/0001-33",
                    contact_name="Contato com Tel RCA",
                    phone="11988881111",
                ),
                ContactIngestItem(
                    company_name="Empresa Delta",
                    company_cnpj="44.444.444/0001-44",
                    contact_name="Número Ruim",
                    phone="11999999999",
                ),
                ContactIngestItem(
                    company_name="Empresa Alfa",
                    company_cnpj="11.111.111/0001-11",
                    contact_name="Recepção Alfa",
                    phone="1130004000",
                ),
            ]
            results = [ingest_and_sanitize_contact(conn, item) for item in items]
            self.assertEqual(
                [r["classification"] for r in results],
                ["valid_unique", "ambiguous_shared_phone", "rca_phone", "invalid", "legitimate_central"],
            )

            pending = conn.execute("SELECT * FROM review_queue WHERE status = 'pending'").fetchall()
            self.assertEqual(len(pending), 3)

            ambiguous_id = results[1]["review_id"]
            res = resolve_review_case(
                conn,
                ambiguous_id,
                ReviewResolution(
                    resolution_action="assign_rca",
                    resolution_note="Confirmado vínculo com RCA-01 após checagem",
                    resolved_by="gestor_comercial",
                    target_rca_id=rca_id,
                ),
            )
            self.assertEqual(res["status"], "resolved")
            hist = conn.execute("SELECT * FROM ownership_history WHERE contact_id = ?", (results[1]["contact_id"],)).fetchall()
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["new_rca_id"], rca_id)

    def test_csv_connector_and_idempotent_sdr_whatsapp_and_sale(self) -> None:
        with db_session(self.db_path) as conn:
            now = utc_now_iso()
            cur = conn.execute(
                "INSERT INTO rcas (code, name, region, active, created_at) VALUES (?, ?, ?, 1, ?)",
                ("RCA-02", "Ana Silva", "RJ", now),
            )
            rca_id = int(cur.lastrowid)

            csv_data = (
                "company_name,company_cnpj,brand,contact_name,phone,rca_code,opt_in,opt_in_source\n"
                "Loja Carioca,55555555000155,MarcaPiloto,Pedro Buyer,21976543210,RCA-02,true,site\n"
            )
            for item in CSVConnector().parse_contacts(csv_data):
                ingest_and_sanitize_contact(conn, item)

            lead_req = LeadIngestRequest(
                idempotency_key="evt-lead-001",
                external_id="CRM-999",
                brand="MarcaPiloto",
                source="whatsapp_inbound",
                name="Pedro Buyer",
                phone="(21) 97654-3210",
                message="Quero fazer um orçamento urgente",
                opt_in=True,
            )
            first = ingest_lead_idempotent(conn, lead_req)
            self.assertFalse(first["idempotent_replay"])
            self.assertEqual(first["status"], "qualified_and_distributed")
            self.assertEqual(first["owner_rca_id"], rca_id)

            replay = ingest_lead_idempotent(conn, lead_req)
            self.assertTrue(replay["idempotent_replay"])
            self.assertEqual(replay["lead_id"], first["lead_id"])

            with self.assertRaises(ValueError):
                ingest_lead_idempotent(conn, lead_req.model_copy(update={"message": "Outra mensagem"}))

            lead_id = first["lead_id"]
            contact_id = first["contact_id"]

            # Unapproved template outside 24h window -> blocked
            with self.assertRaises(PermissionError):
                send_whatsapp_message(
                    conn,
                    WhatsAppOutboundRequest(
                        lead_id=lead_id,
                        category="UTILITY",
                        market="BR",
                        template_name="nao_aprovado",
                        body="Olá!",
                        within_24h_window=False,
                    ),
                )

            # Inside 24h window -> still charges cost from pricing table
            ok_msg = send_whatsapp_message(
                conn,
                WhatsAppOutboundRequest(
                    lead_id=lead_id,
                    category="SERVICE",
                    market="BR",
                    body="Olá Pedro, já encaminhei para a Ana!",
                    within_24h_window=True,
                ),
            )
            self.assertEqual(ok_msg["cost_brl"], 0.16)

            # Opt-out immediately blocks subsequent messages
            register_opt_out(conn, contact_id, "SAIR")
            with self.assertRaises(PermissionError):
                send_whatsapp_message(
                    conn,
                    WhatsAppOutboundRequest(
                        lead_id=lead_id,
                        category="SERVICE",
                        market="BR",
                        body="Tentativa pós opt-out",
                        within_24h_window=True,
                    ),
                )

            # Human handoff on exception message
            handoff = ingest_lead_idempotent(
                conn,
                LeadIngestRequest(
                    idempotency_key="evt-lead-002",
                    brand="MarcaPiloto",
                    source="site",
                    name="Lucas Exceção",
                    phone="11966665555",
                    message="Quero falar com um atendente humano",
                ),
            )
            self.assertEqual(handoff["status"], "exception_human_handoff")

            # Three-role sale attribution
            sale = record_sale_attribution(
                conn,
                SaleAttributionRequest(
                    lead_id=lead_id,
                    relationship_rca_id=rca_id,
                    opportunity_owner="sdr_ai_pilot",
                    sale_owner="vendedor_interno_01",
                    amount_brl=10000.0,
                    commission_rate=0.05,
                ),
            )
            self.assertEqual(sale["commission_brl"], 500.0)

    def test_inbound_conversation_and_human_handoff_lifecycle(self) -> None:
        with db_session(self.db_path) as conn:
            lead = ingest_lead_idempotent(
                conn,
                LeadIngestRequest(
                    idempotency_key="evt-chat-01",
                    brand="MarcaPiloto",
                    source="whatsapp_inbound",
                    name="Cliente Chat",
                    phone="11971234567",
                    message="Olá, bom dia",
                    opt_in=True,
                ),
            )
            lead_id = lead["lead_id"]
            self.assertEqual(lead["status"], "distributed")

            # Inbound commercial intent upgrades status to qualified_and_distributed
            reply = receive_inbound_message(conn, lead_id, "Gostaria de cotação e preço para pedido")
            self.assertEqual(reply["status"], "qualified_and_distributed")
            self.assertGreaterEqual(reply["qualification_score"], 60)

            # Escalate -> Claim by human operator -> Return to SDR
            esc_res = manage_lead_handoff(conn, lead_id, "escalate_to_human", "sup_01", "Dúvida técnica")
            self.assertEqual(esc_res["status"], "exception_human_handoff")

            claim_res = manage_lead_handoff(conn, lead_id, "claim_by_operator", "atendente_02", "Assumindo conversa")
            self.assertEqual(claim_res["status"], "in_human_attendance")
            self.assertEqual(claim_res["sdr_assignee"], "atendente_02")

            ret_res = manage_lead_handoff(conn, lead_id, "return_to_sdr", "atendente_02", "Resolvido")
            self.assertEqual(ret_res["status"], "qualified_and_distributed")

            # Inbound 'SAIR' triggers automatic opt-out
            stop_res = receive_inbound_message(conn, lead_id, "SAIR")
            self.assertTrue(stop_res["opted_out"])
            self.assertEqual(stop_res["status"], "exception_human_handoff")

    def test_sla_breach_commission_split_dossier_and_whatsapp_finops(self) -> None:
        with db_session(self.db_path) as conn:
            now = utc_now_iso()
            cur = conn.execute(
                "INSERT INTO rcas (code, name, region, active, created_at) VALUES (?, ?, ?, 1, ?)",
                ("RCA-09", "Roberto Carteira", "MG", now),
            )
            rca_id = int(cur.lastrowid)

            ingest_and_sanitize_contact(
                conn,
                ContactIngestItem(
                    company_name="Minas Atacado Ltda",
                    company_cnpj="88.888.888/0001-88",
                    brand="MarcaPiloto",
                    contact_name="Helena Suprimentos",
                    phone="31987654321",
                    rca_code="RCA-09",
                    opt_in=True,
                    opt_in_source="contrato_b2b",
                ),
            )

            lead = ingest_lead_idempotent(
                conn,
                LeadIngestRequest(
                    idempotency_key="evt-sla-001",
                    brand="MarcaPiloto",
                    source="whatsapp_inbound",
                    name="Helena Suprimentos",
                    phone="(31) 98765-4321",
                    message="Preciso de orçamento urgente para 350 unidades ainda hoje",
                    opt_in=True,
                ),
            )
            lead_id = lead["lead_id"]
            self.assertEqual(lead["owner_rca_id"], rca_id)

            # 1. Trigger SLA Breach rescue -> preserves RCA wallet ownership
            sla = trigger_lead_sla_breach(conn, lead_id, "central_resgate_01", "2h sem resposta do RCA")
            self.assertTrue(sla["sla_breached"])
            self.assertEqual(sla["preserved_owner_rca_id"], rca_id)

            # 2. Verify Handoff Dossier extraction
            dossier = build_handoff_dossier(conn, lead_id)
            self.assertEqual(dossier["extracted_context"]["volume"], "350 unidades")
            self.assertIn("Alta", dossier["extracted_context"]["urgency"])
            self.assertTrue(dossier["wallet_governance"]["sla_breached"])
            self.assertIn("60%", dossier["wallet_governance"]["split_recommendation"])

            # 3. Auto-split commission 60% RCA / 40% Central on sale conversion
            sale = record_sale_attribution(
                conn,
                SaleAttributionRequest(
                    lead_id=lead_id,
                    opportunity_owner="central_resgate_01",
                    sale_owner="central_resgate_01",
                    amount_brl=20000.0,
                    commission_rate=0.05,  # Total commission = R$ 1000.00
                    split_mode="auto",
                    rca_share_pct=60.0,
                ),
            )
            self.assertEqual(sale["split_mode"], "sla_shared_split")
            self.assertEqual(sale["commission_brl"], 1000.0)
            self.assertEqual(sale["rca_commission_brl"], 600.0)
            self.assertEqual(sale["central_commission_brl"], 400.0)

            # 4. FinOps: Promotional wording in UTILITY triggers Meta reclassification warning
            tpl = create_whatsapp_template(
                conn,
                WhatsAppTemplateCreate(
                    name="aviso_com_desconto_v1",
                    brand="MarcaPiloto",
                    category="UTILITY",
                    body_text="Olá {{1}}! Aproveite nossa promoção com desconto exclusivo hoje!",
                    quick_replies=["Quero", "SAIR"],
                ),
            )
            self.assertIsNotNone(tpl["reclassification_warning"])

            # 5. FinOps Hard-Cap blocks outbound messages exceeding monthly budget
            update_whatsapp_budget(
                conn,
                WhatsAppBudgetUpdate(
                    market="BR",
                    monthly_budget_brl=0.10,  # Lower than SERVICE R$ 0.16
                    alert_threshold_pct=80,
                    enforce_hard_cap=True,
                ),
            )
            with self.assertRaises(PermissionError):
                send_whatsapp_message(
                    conn,
                    WhatsAppOutboundRequest(
                        lead_id=lead_id,
                        category="SERVICE",
                        market="BR",
                        body="Mensagem bloqueada pelo teto FinOps",
                        within_24h_window=True,
                    ),
                )

            summary = get_whatsapp_finops_summary(conn, "BR")
            self.assertGreaterEqual(len(summary["templates"]), 5)
            self.assertEqual(summary["budget"]["monthly_budget_brl"], 0.10)

    def test_rbac_api_isolation_and_demo_seed(self) -> None:
        app = create_app(self.db_path)
        endpoints = {r.path: r.endpoint for r in app.routes if hasattr(r, "endpoint")}

        def make_req(role: str, rca_id: int | None = None) -> Request:
            headers = [(b"x-lux-role", role.encode())]
            if rca_id is not None:
                headers.append((b"x-lux-rca-id", str(rca_id).encode()))
            return Request({"type": "http", "headers": headers})

        seed_res = endpoints["/api/demo/seed"]()
        self.assertEqual(seed_res["status"], "seeded")

        rcas = endpoints["/api/rcas"]()
        rca1 = next(r["id"] for r in rcas if r["code"] == "RCA-01")
        rca2 = next(r["id"] for r in rcas if r["code"] == "RCA-02")

        mgr_metrics = endpoints["/api/dashboard/metrics"](make_req("manager"))
        self.assertEqual(mgr_metrics["contacts"], 7)
        self.assertGreater(mgr_metrics["pending_reviews"], 0)

        # RCA-01 only sees its own wallet contacts/leads, 0 global reviews, and 0 audit rows
        rca_metrics = endpoints["/api/dashboard/metrics"](make_req("rca", rca1))
        rca_contacts = endpoints["/api/contacts"](make_req("rca", rca1))
        self.assertLess(len(rca_contacts), mgr_metrics["contacts"])
        self.assertTrue(all(c["owner_rca_id"] == rca1 for c in rca_contacts))
        self.assertEqual(rca_metrics["pending_reviews"], 0)
        self.assertEqual(endpoints["/api/reviews"](make_req("rca", rca1), status="pending"), [])
        self.assertEqual(endpoints["/api/audit"](make_req("rca", rca1)), [])

        # RCA-01 cannot inspect RCA-02 contact 360 view
        all_contacts = endpoints["/api/contacts"](make_req("manager"))
        other_contact = next(c for c in all_contacts if c["owner_rca_id"] == rca2)
        with self.assertRaises(HTTPException) as ctx:
            endpoints["/api/contacts/{contact_id}/360"](other_contact["id"], make_req("rca", rca1))
        self.assertEqual(ctx.exception.status_code, 403)

        # Central role cannot transfer RCA wallet or change FinOps budget
        with self.assertRaises(HTTPException) as ctx_tr:
            endpoints["/api/contacts/{contact_id}/assign-rca"](
                other_contact["id"],
                ContactAssignRCARequest(rca_id=rca1, reason="Tentativa", decided_by="central"),
                make_req("central"),
            )
        self.assertEqual(ctx_tr.exception.status_code, 403)

        with self.assertRaises(HTTPException) as ctx_fin:
            endpoints["/api/whatsapp/budget"](
                WhatsAppBudgetUpdate(market="BR", monthly_budget_brl=100.0),
                make_req("central"),
            )
        self.assertEqual(ctx_fin.exception.status_code, 403)

        # Central role CAN rescue SLA on an open lead while preserving RCA wallet
        open_lead = next(l for l in endpoints["/api/sdr/leads"](make_req("manager")) if l["status"] != "converted" and l["owner_rca_id"])
        dossier = endpoints["/api/sdr/leads/{lead_id}/dossier"](open_lead["id"], make_req("central"))
        self.assertIn("extracted_context", dossier)
        sla_res = endpoints["/api/sdr/leads/{lead_id}/sla-breach"](
            open_lead["id"], LeadSLABreachRequest(), make_req("central")
        )
        self.assertTrue(sla_res["sla_breached"])
        self.assertEqual(sla_res["preserved_owner_rca_id"], open_lead["owner_rca_id"])


if __name__ == "__main__":
    unittest.main()
