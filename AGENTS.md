# AGENTS.md — Repository Invariants & Experimentation Guardrails

This file defines non-negotiable engineering and statistical invariants for **`funnel-ab-analytics` (Onboarding Funnel & A/B Acquisition Analytics)**.

## 1. Data Privacy & Synthetic-Only Mandate
- **Synthetic User & Event Data Only:** All user IDs, funnel timestamps, acquisition channels, KYC flags, and retention events in `src/` and `data/` MUST be 100% synthetically generated. Never commit real customer PII, device fingerprints, or proprietary company telemetry.
- **Zero Network Calls & Zero Secrets:** Scripts, SQL parity checks, and `pytest` suites MUST run completely offline with zero external HTTP calls and zero hardcoded API keys or credentials.

## 2. Determinism & Reproducibility
- **Explicit Seeds:** All stochastic generation MUST use an isolated `random.Random(seed)` instance (default `seed = 42`, configurable via `--seed`), never unseeded global random state.
- **Stable Ordering & Fixed As-Of Date:** Exported CSV and JSON artifacts in `data/` MUST use deterministic sorting, fixed `as_of_date = "2026-12-31"`, and sorted JSON keys so repeated runs with identical arguments produce byte-identical outputs.

## 3. Funnel, Statistical & Decision-Gate Invariants
- **Funnel Monotonicity:** Stage counts MUST satisfy `Install >= Signup >= KYC_Verified >= Activated_First_Txn >= 0` across every experiment arm, channel, platform, and cohort.
- **Statistical Bounds:**
  - All conversion, retention, drop-off, and guardrail rates MUST lie strictly within `[0.0, 1.0]`.
  - Two-sided $p$-values (`z_test_pvalue` and `srm_pvalue`) MUST lie within `[0.0, 1.0]`.
  - Confidence intervals MUST satisfy `ci_lower <= abs_lift <= ci_high`.
  - Achieved power MUST lie within `[0.0, 1.0]`.
- **SRM & Guardrail Priority:**
  - Sample Ratio Mismatch (`srm_pvalue < 0.001`) MUST automatically block `SHIP` and force `HOLD`.
  - Severe guardrail regression (KYC rejection jump or W1 early-churn spike breaching threshold) or significant negative lift MUST block `SHIP` and force `HOLD`.
- **Dual-Backend & SQL Parity:** `numpy`/`pandas`/`scipy` execution and `--pure-python` (`math`) fallback MUST agree within `1e-6`, and `sql/funnel_and_cohort_mart.sql` MUST match Python stage counts, channel conversions, and cohort retention rates within `1e-6`.

## 4. Cross-Platform Safety & Required Verification
- Terminal stdout tables MUST remain pure ASCII (`cp1252` + `UTF-8` safe).
- Before committing or pushing any change, run and verify:
  ```bash
  python src/ab_funnel_analysis.py
  pytest -q
  ```
