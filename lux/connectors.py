"""CRM-agnostic connector interface and CSV/Generic Webhook adapters for Lux."""

from __future__ import annotations

import csv
import io
from abc import ABC, abstractmethod
from typing import Any

from lux.models import ContactIngestItem


class CRMConnector(ABC):
    """Port interface so Lux can plug into any CRM without changing core domain logic."""

    @abstractmethod
    def parse_contacts(self, raw_payload: Any) -> list[ContactIngestItem]:
        """Convert external CRM data into normalized ContactIngestItem objects."""

    @abstractmethod
    def format_lead_result(self, lead_record: dict[str, Any]) -> dict[str, Any]:
        """Format a Lux lead/attribution result for pushing back to an external CRM."""


class CSVConnector(CRMConnector):
    """Adapter for CSV imports exported from any CRM or spreadsheet."""

    def parse_contacts(self, raw_payload: str) -> list[ContactIngestItem]:
        reader = csv.DictReader(io.StringIO(raw_payload))
        items: list[ContactIngestItem] = []
        for row in reader:
            items.append(
                ContactIngestItem(
                    company_name=row.get("company_name", "").strip() or "Empresa Sem Nome",
                    company_cnpj=(row.get("company_cnpj") or "").strip() or None,
                    brand=(row.get("brand") or "default").strip(),
                    contact_name=row.get("contact_name", "").strip() or "Contato Sem Nome",
                    email=(row.get("email") or "").strip() or None,
                    role=(row.get("role") or "").strip() or None,
                    phone=row.get("phone", "").strip(),
                    rca_code=(row.get("rca_code") or "").strip() or None,
                    source=(row.get("source") or "csv_import").strip(),
                    opt_in=str(row.get("opt_in", "")).strip().lower() in {"1", "true", "sim", "yes"},
                    opt_in_source=(row.get("opt_in_source") or "").strip() or None,
                )
            )
        return items

    def format_lead_result(self, lead_record: dict[str, Any]) -> dict[str, Any]:
        return {
            "external_id": lead_record.get("external_id"),
            "lux_lead_id": lead_record.get("lead_id") or lead_record.get("id"),
            "status": lead_record.get("status"),
            "owner_rca_id": lead_record.get("owner_rca_id"),
            "qualification_score": lead_record.get("qualification_score"),
        }
