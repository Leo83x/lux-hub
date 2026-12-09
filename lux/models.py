"""Pydantic schemas for Lux API and domain services."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class CompanyCreate(BaseModel):
    name: str = Field(..., min_length=1)
    cnpj: str | None = None
    brand: str = "default"


class RCACreate(BaseModel):
    code: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    email: str | None = None
    region: str | None = None
    phones: list[str] = Field(default_factory=list)


class LegitimateCentralCreate(BaseModel):
    company_id: int | None = None
    label: str = Field(..., min_length=1)
    phone: str = Field(..., min_length=1)
    evidence_source: str = Field(..., min_length=1)


class ContactIngestItem(BaseModel):
    company_name: str = Field(..., min_length=1)
    company_cnpj: str | None = None
    brand: str = "default"
    contact_name: str = Field(..., min_length=1)
    email: str | None = None
    role: str | None = None
    phone: str = Field(..., min_length=1)
    rca_code: str | None = None
    source: str = "crm_import"
    opt_in: bool = False
    opt_in_source: str | None = None


class ReviewResolution(BaseModel):
    resolution_action: Literal[
        "confirm_same_contact",
        "mark_shared_central",
        "keep_separate",
        "mark_invalid_phone",
        "assign_rca",
    ]
    resolution_note: str = Field(..., min_length=1)
    resolved_by: str = Field(..., min_length=1)
    target_rca_id: int | None = None
    target_contact_id: int | None = None


class LeadIngestRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=1)
    external_id: str | None = None
    brand: str = Field(..., min_length=1)
    source: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    phone: str = Field(..., min_length=1)
    company_cnpj: str | None = None
    message: str | None = None
    opt_in: bool = False
    opt_in_source: str | None = None


class WhatsAppOutboundRequest(BaseModel):
    lead_id: int
    category: Literal["MARKETING", "UTILITY", "AUTHENTICATION", "SERVICE"]
    market: str = "BR"
    template_name: str | None = None
    body: str = Field(..., min_length=1)
    within_24h_window: bool = False


class WhatsAppOptOutRequest(BaseModel):
    contact_id: int
    reason: str = "user_requested_opt_out"


class WhatsAppInboundRequest(BaseModel):
    lead_id: int
    body: str = Field(..., min_length=1)


class WhatsAppTemplateCreate(BaseModel):
    name: str = Field(..., min_length=3)
    brand: str = "MarcaPiloto"
    category: Literal["MARKETING", "UTILITY", "AUTHENTICATION"]
    body_text: str = Field(..., min_length=5)
    quick_replies: list[str] = Field(default_factory=list)


class WhatsAppBudgetUpdate(BaseModel):
    market: str = "BR"
    monthly_budget_brl: float = Field(..., gt=0)
    alert_threshold_pct: int = Field(default=80, ge=10, le=100)
    enforce_hard_cap: bool = True


class ContactAssignRCARequest(BaseModel):
    rca_id: int | None = None
    reason: str = Field(..., min_length=1)
    decided_by: str = Field(..., min_length=1)


class ContactOptInRequest(BaseModel):
    opt_in: bool = True
    source: str = "painel_operacional"
    actor: str = "operador_painel"


class LeadHandoffRequest(BaseModel):
    action: Literal["escalate_to_human", "claim_by_operator", "return_to_sdr"]
    operator: str = Field(..., min_length=1)
    note: str = Field(..., min_length=1)


class LeadSLABreachRequest(BaseModel):
    rescued_by: str = "central_resgate_sla"
    reason: str = "Prazo de resposta do RCA expirado (SLA Anti-Lead Esquecido)"


class SaleAttributionRequest(BaseModel):
    lead_id: int
    relationship_rca_id: int | None = None
    opportunity_owner: str = Field(..., min_length=1)
    sale_owner: str = Field(..., min_length=1)
    amount_brl: float = Field(..., gt=0)
    commission_rate: float = Field(..., ge=0, le=1)
    split_mode: Literal["auto", "standard_100_rca", "sla_shared_split"] = "auto"
    rca_share_pct: float = Field(default=60.0, ge=0, le=100)


class GenericResponse(BaseModel):
    status: str
    data: dict[str, Any]
