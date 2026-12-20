# Authorship & Reference Basis of Experiment 1 Scenarios (N = 165)

- **Core Scenarios C1–C6 (`C1-01` to `C6-20`, n = 120; `author_source = core_generator`):**
  Generated deterministically (`seed = 42`) by `experiments/run_experiment1.py` (Kishore T U). These six classes test the formal rules in `experiments/claim_engine.py` and are disclosed in the manuscript as rule-derived core checks.

- **Adversarial Batch 1 — C7, C8 (first 11), and C9 (`IND-001` to `IND-025`, n = 25; `author_source = ai_assisted_batch1_eu_patterns`):**
  Created by Kishore T U with AI assistance to model honey-fraud patterns documented in public regulatory investigations. Contains 9 pre-weighing physical-adulteration scenarios with clean digital records (`C7`), 11 documentary-fraud scenarios (`C8`), and 5 valid multi-apiary blends with 0.01–0.02 kg rounding residuals (`C9`).

- **Adversarial Batch 2 — C8 expansion (`IND-026` to `IND-045`, n = 20; `author_source = ai_assisted_batch2_eu_patterns`):**
  Created by Kishore T U with AI assistance from documented regulatory honey-fraud patterns without modifying `claim_engine.py` or changing any ground-truth verdict after running the engine.

## Public Regulatory Reports Referenced During Case Design
- European Commission DG SANTE, JRC, and OLAF — EU Coordinated Action "From the Hives" (Honey 2021–2022; published March 2023) and OLAF Annual Reports (2022, 2023)
- European Commission — Alert and Cooperation Network (ACN) Annual Reports (2022, 2023, 2024)
- European Commission JRC — Technical Report on Honey Authenticity (JRC104749, 2016)
- UK Food Standards Agency (FSA) — Review of Methods Applied in the 'From the Hives' Survey on Honey Authenticity (February 2025)
- U.S. Food and Drug Administration (FDA) — FY21/22 Sample Collection and Analysis of Imported Honey for Economically Motivated Adulteration (2024)
