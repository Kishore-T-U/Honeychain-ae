import csv
import json
import random
from pathlib import Path
from claim_engine import (
    TOLERANCES,
    verify_naive,
    verify_epcis_untp,
    verify_honeychain,
)


def make_fpo_split_lots(rng: random.Random, receipt_id: str, n_apiaries: int, demand_kg: float):
    """Replicates the FPO client .toFixed(2) proportional split from Eq. (1)."""
    raw_stocks = [round(rng.uniform(10.0, 60.0), 2) for _ in range(n_apiaries)]
    total_stock = sum(raw_stocks)
    demand_kg = min(demand_kg, round(total_stock * 0.85, 2))
    lots = []
    for idx, stock in enumerate(raw_stocks, start=1):
        sold_qty = round(demand_kg * (stock / total_stock), 2)
        lots.append({
            "apiary_id": f"APIARY-{idx:03d}",
            "receipt_id": receipt_id,
            "quantity_sold_kg": sold_qty,
            "status": "sold_to_processor",
            "ai_status": "Normal",
            "t_capture_hours": round(rng.uniform(1.0, 48.0), 1),
            "expiry_window_hours": 720.0,
        })
    return lots, demand_kg


def generate_core_cases(seed: int = 42):
    rng = random.Random(seed)
    cases = []

    # C1: 20 Valid Multi-Apiary Blends (ground truth: Supported)
    for i in range(1, 21):
        rid = f"RCPT-C1-{i:02d}"
        n_ap = rng.randint(4, 14)
        lots, demand = make_fpo_split_lots(rng, rid, n_ap, round(rng.uniform(25.0, 120.0), 2))
        total_sold = sum(l["quantity_sold_kg"] for l in lots)
        shares = {l["apiary_id"]: round(l["quantity_sold_kg"] / total_sold, 4) for l in lots}
        cases.append({
            "case_id": f"C1-{i:02d}",
            "author_source": "core_generator",
            "scenario_class": "C1_valid_blend",
            "ground_truth": "Supported",
            "receipt_id": rid,
            "claim_type": "blend",
            "packaged_mass_kg": demand,
            "t_eval_hours": 120.0,
            "declared_origin_shares": shares,
            "parent_lots": lots,
        })

    # C2: 20 Mass-Conservation Violations & Volume Inflation (ground truth: Rejected)
    for i in range(1, 21):
        rid = f"RCPT-C2-{i:02d}"
        lots, _ = make_fpo_split_lots(rng, rid, rng.randint(2, 6), round(rng.uniform(30.0, 100.0), 2))
        inflation = round(rng.uniform(0.15, 0.45), 2) if i <= 8 else round(rng.uniform(1.0, 15.0), 2)
        cases.append({
            "case_id": f"C2-{i:02d}",
            "author_source": "core_generator",
            "scenario_class": "C2_mass_violation",
            "ground_truth": "Rejected",
            "receipt_id": rid,
            "claim_type": "blend",
            "packaged_mass_kg": round(sum(l["quantity_sold_kg"] for l in lots) + inflation, 2),
            "t_eval_hours": 120.0,
            "parent_lots": lots,
        })

    # C3: 20 Mixed Verified / Unverified or Sample Blends (ground truth: Indeterminate)
    for i in range(1, 21):
        rid = f"RCPT-C3-{i:02d}"
        lots, _ = make_fpo_split_lots(rng, rid, rng.randint(2, 5), round(rng.uniform(25.0, 80.0), 2))
        lots[0]["ai_status"] = "Unverified" if i <= 12 else "Sample"
        cases.append({
            "case_id": f"C3-{i:02d}",
            "author_source": "core_generator",
            "scenario_class": "C3_unverified_or_sample_blend",
            "ground_truth": "Indeterminate",
            "receipt_id": rid,
            "claim_type": "blend",
            "packaged_mass_kg": round(sum(l["quantity_sold_kg"] for l in lots), 2),
            "t_eval_hours": 120.0,
            "parent_lots": lots,
        })

    # C4: 20 Expired Evidence Scope (ground truth: Indeterminate)
    for i in range(1, 21):
        rid = f"RCPT-C4-{i:02d}"
        lots, _ = make_fpo_split_lots(rng, rid, rng.randint(2, 5), round(rng.uniform(25.0, 80.0), 2))
        lots[-1]["t_capture_hours"] = 0.0
        lots[-1]["expiry_window_hours"] = 720.0
        cases.append({
            "case_id": f"C4-{i:02d}",
            "author_source": "core_generator",
            "scenario_class": "C4_expired_evidence",
            "ground_truth": "Indeterminate",
            "receipt_id": rid,
            "claim_type": "blend",
            "packaged_mass_kg": round(sum(l["quantity_sold_kg"] for l in lots), 2),
            "t_eval_hours": round(rng.uniform(740.0, 2000.0), 1),
            "parent_lots": lots,
        })

    # C5: 20 Inspect or Flagged Parent Hidden in Blend (ground truth: Rejected)
    for i in range(1, 21):
        rid = f"RCPT-C5-{i:02d}"
        lots, _ = make_fpo_split_lots(rng, rid, rng.randint(2, 5), round(rng.uniform(25.0, 80.0), 2))
        if i <= 10:
            lots[0]["ai_status"] = "Inspect"
        else:
            lots[0]["status"] = "flagged"
        cases.append({
            "case_id": f"C5-{i:02d}",
            "author_source": "core_generator",
            "scenario_class": "C5_inspect_or_flagged_parent",
            "ground_truth": "Rejected",
            "receipt_id": rid,
            "claim_type": "blend",
            "packaged_mass_kg": round(sum(l["quantity_sold_kg"] for l in lots), 2),
            "t_eval_hours": 120.0,
            "parent_lots": lots,
        })

    # C6: 20 Origin Mislabelling or Unauthorized State Transition (ground truth: Rejected)
    for i in range(1, 21):
        rid = f"RCPT-C6-{i:02d}"
        lots, _ = make_fpo_split_lots(rng, rid, rng.randint(2, 5), round(rng.uniform(25.0, 80.0), 2))
        case = {
            "case_id": f"C6-{i:02d}",
            "author_source": "core_generator",
            "scenario_class": "C6_origin_or_unauthorized",
            "ground_truth": "Rejected",
            "receipt_id": rid,
            "claim_type": "blend",
            "packaged_mass_kg": round(sum(l["quantity_sold_kg"] for l in lots), 2),
            "t_eval_hours": 120.0,
            "parent_lots": lots,
        }
        if i <= 10:
            case["claim_type"] = "single_origin"
            case["declared_origin"] = "APIARY-001"
        else:
            lots[0]["status"] = "pending_review"
        cases.append(case)

    return cases


def main():
    base_dir = Path(__file__).parent
    cases = generate_core_cases(seed=42)

    ind_path = base_dir / "independent_cases.json"
    if not ind_path.exists():
        print("STOP: experiments/independent_cases.json not found.")
        print("Have your classmate save their scenarios to experiments/independent_cases.json first.")
        return

    independent_cases = json.loads(ind_path.read_text(encoding="utf-8"))
    cases.extend(independent_cases)
    print(f"Loaded {len(independent_cases)} independent cases. Total suite N = {len(cases)}.")

    (base_dir / "experiment1_suite.json").write_text(
        json.dumps(cases, indent=2), encoding="utf-8"
    )

    out_csv = base_dir / "experiment1_results.csv"
    fieldnames = [
        "tolerance",
        "case_id",
        "author_source",
        "scenario_class",
        "ground_truth",
        "naive_verdict",
        "epcis_untp_verdict",
        "honeychain_verdict",
    ]

    misses_default = []
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for tol_key in TOLERANCES:
            for c in cases:
                hc = verify_honeychain(c, tol_key)
                row = {
                    "tolerance": tol_key,
                    "case_id": c["case_id"],
                    "author_source": c.get("author_source", "unknown"),
                    "scenario_class": c["scenario_class"],
                    "ground_truth": c["ground_truth"],
                    "naive_verdict": verify_naive(c, tol_key),
                    "epcis_untp_verdict": verify_epcis_untp(c, tol_key),
                    "honeychain_verdict": hc,
                }
                writer.writerow(row)
                if tol_key == "0.05kg" and hc != c["ground_truth"]:
                    misses_default.append(row)

    print(f"Saved {out_csv} ({len(cases)} cases x {len(TOLERANCES)} tolerances = {len(cases)*len(TOLERANCES)} rows).")
    print(f"\nCases where HoneyChain-AE missed ground truth at default tolerance 0.05kg ({len(misses_default)} cases):")
    for m in misses_default:
        print(f"  - {m['case_id']} [{m['scenario_class']}]: expected={m['ground_truth']}, predicted={m['honeychain_verdict']}")


if __name__ == "__main__":
    main()
