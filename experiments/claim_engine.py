from __future__ import annotations
from typing import Any, Dict

TOLERANCES = {
    "0.00kg": ("abs", 0.00),
    "0.05kg": ("abs", 0.05),
    "0.50kg": ("abs", 0.50),
    "1.0pct": ("rel", 0.01),
}

VALID_DOWNSTREAM_STATUSES = {
    "authorized",
    "payment_pending",
    "sold_to_processor",
    "fully_bottled",
}


def _mass_within_tol(total_sold: float, packaged_mass: float, tol_key: str) -> bool:
    mode, val = TOLERANCES[tol_key]
    limit = val if mode == "abs" else val * packaged_mass
    return abs(total_sold - packaged_mass) <= (limit + 1e-9)


def verify_naive(case: Dict[str, Any], tol_key: str = "0.05kg") -> str:
    """Baseline 1: confirms record existence, receipt_id links, and non-negative masses only."""
    receipt_id = case.get("receipt_id")
    lots = case.get("parent_lots", [])
    packaged_mass = float(case.get("packaged_mass_kg", 0.0))

    if not receipt_id or not lots or packaged_mass <= 0:
        return "Rejected"

    for lot in lots:
        if lot.get("record_missing", False):
            continue
        if lot.get("receipt_id") != receipt_id or float(lot.get("quantity_sold_kg", -1)) <= 0:
            return "Rejected"
    return "Supported"


def verify_epcis_untp(case: Dict[str, Any], tol_key: str = "0.05kg") -> str:
    """
    Baseline 2 (GS1 EPCIS / UNTP-aligned): checks parent-child transformation links,
    batch mass conservation, and credential presence, without conflict propagation
    or an Indeterminate verdict.
    """
    receipt_id = case.get("receipt_id")
    lots = case.get("parent_lots", [])
    packaged_mass = float(case.get("packaged_mass_kg", 0.0))

    if not receipt_id or not lots or packaged_mass <= 0:
        return "Rejected"

    active_lots = [l for l in lots if not l.get("record_missing", False)]
    if not active_lots:
        return "Rejected"

    for lot in active_lots:
        if lot.get("receipt_id") != receipt_id or float(lot.get("quantity_sold_kg", 0)) <= 0:
            return "Rejected"

    total_sold = sum(float(l["quantity_sold_kg"]) for l in active_lots)
    if not _mass_within_tol(total_sold, packaged_mass, tol_key):
        return "Rejected"

    has_any_credential = any(
        l.get("ai_status") not in (None, "", "Unverified") for l in active_lots
    )
    if not has_any_credential:
        return "Rejected"

    return "Supported"


def verify_honeychain(case: Dict[str, Any], tol_key: str = "0.05kg") -> str:
    """HoneyChain-AE Transformation-Aware Claim Verification Engine (Eqs. 7-10)."""
    receipt_id = case.get("receipt_id")
    lots = case.get("parent_lots", [])
    packaged_mass = float(case.get("packaged_mass_kg", 0.0))
    t_eval_h = float(case.get("t_eval_hours", 0.0))
    claim_type = case.get("claim_type", "blend")
    declared_shares: Dict[str, float] | None = case.get("declared_origin_shares")

    if not receipt_id or not lots or packaged_mass <= 0:
        return "Rejected"

    has_missing = any(l.get("record_missing", False) for l in lots)
    active_lots = [l for l in lots if not l.get("record_missing", False)]
    if not active_lots:
        return "Indeterminate"

    # 1. Lineage linkage & Eq. (9) Phi_risk (no Inspect, flagged, dropped, or unapproved parent)
    for lot in active_lots:
        if lot.get("receipt_id") != receipt_id:
            return "Rejected"
        if lot.get("ai_status") == "Inspect":
            return "Rejected"
        if lot.get("status") not in VALID_DOWNSTREAM_STATUSES:
            return "Rejected"

    # 2. Eq. (8) Phi_mass (checked when all parent lot masses are intact)
    total_sold = sum(float(l["quantity_sold_kg"]) for l in active_lots)
    if not has_missing and not _mass_within_tol(total_sold, packaged_mass, tol_key):
        return "Rejected"

    # 3. Eq. (10) Phi_orig (single-origin and declared origin-share checks)
    apiary_totals: Dict[str, float] = {}
    for lot in active_lots:
        aid = lot["apiary_id"]
        apiary_totals[aid] = apiary_totals.get(aid, 0.0) + float(lot["quantity_sold_kg"])

    if claim_type == "single_origin":
        if len(apiary_totals) > 1:
            return "Rejected"
        declared_origin = case.get("declared_origin")
        if declared_origin and declared_origin not in apiary_totals:
            return "Rejected"

    if not has_missing and declared_shares and total_sold > 0:
        share_bound = 0.01
        for aid, dec_share in declared_shares.items():
            actual_share = apiary_totals.get(aid, 0.0) / total_sold
            if abs(actual_share - float(dec_share)) > share_bound:
                return "Rejected"

    # 4. Eq. (7) Phi_exp & missing/Sample/Unverified evidence -> Indeterminate
    if has_missing:
        return "Indeterminate"

    for lot in active_lots:
        age_h = t_eval_h - float(lot.get("t_capture_hours", 0.0))
        exp_h = float(lot.get("expiry_window_hours", 720.0))
        if age_h > exp_h or age_h < 0:
            return "Indeterminate"
        if lot.get("ai_status") in ("Sample", "Unverified", None, ""):
            return "Indeterminate"

    return "Supported"
