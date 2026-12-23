# A/B Experimentation Governance Checklist (Pre-Launch & Post-Launch)

**Author:** Devendra Singh Rajawat (`devendrasinghr284`)  
**Practice:** Pinkraj Dev Consultancy Services Pvt. Ltd.  
**Scope:** Growth & Product Analytics Experimentation Standards (`funnel-ab-analytics`)

---

## 1. Pre-Launch Checklist (Before Turning Traffic On)

- [ ] **Clear Hypothesis & Primary North Star Metric:** Document exact intervention (`Control` vs `Variant`), expected directional mechanism (`Signup -> KYC_Verified -> Activated_First_Txn`), and single primary decision metric.
- [ ] **Randomization Unit & Spillover Isolation:** Lock randomization unit (`user_id` deterministic hash/assignment) at `Install` before signup screens load so users never switch arms mid-funnel.
- [ ] **Sample Size & MDE Power Calculation:** Compute minimum required sample size per arm ($n_{\text{req}}$) for $\alpha = 0.05$, $80\%$ power ($1 - \beta = 0.80$), and target Minimum Detectable Effect (`MDE = 15%` relative lift) prior to launch; lock fixed experiment horizon (`>= 2` full weekly cycles to span weekday/weekend seasonality).
- [ ] **Guardrail Metrics Registered:** Define explicit hard-stop thresholds on `kyc_rejection_rate` (`HOLD > +2.0 pp`) and `early_churn_w1` (`HOLD > +2.5 pp`) alongside compliance/latency telemetry.
- [ ] **Telemetry & Funnel Monotonicity Verification (A/A Smoke Check):** Confirm event logging fires strictly once per user milestone (`Install >= Signup >= KYC_Verified >= Activated_First_Txn`) across `Android_App`, `iOS_App`, and `Web_Portal`.

---

## 2. During-Flight Monitoring (No Peeking Rules)

- [ ] **Sample Ratio Mismatch (SRM) Early Alert:** Monitor `compute_srm_check` daily (`expected 50/50`, `srm_alpha = 0.001`). Any `SRM p < 0.001` triggers immediate traffic audit (bot filtering, client crash in Variant, or SDK assignment bug) and blocks rollout.
- [ ] **No Optional Stopping / Peeking:** Do NOT ship early solely because `p < 0.05` on Day 2; wait until pre-registered sample size `required_sample_per_arm` and full weekly cohort cycle complete (or use formal sequential testing boundaries).
- [ ] **Novelty & Primacy Effect Tracking:** Compare early cohorts (`2026-W40`..`W41`) against later cohorts (`2026-W46`..`W47`) to confirm lift persists rather than decaying after first-week curiosity.

---

## 3. Post-Launch Readout & Staged Rollout Checklist

- [ ] **Primary Z-Test & Confidence Interval Audit:** Report both relative and absolute lift with 95% unpooled confidence intervals, two-sided `z_pvalue`, and `achieved_power`.
- [ ] **Segment Heterogeneity Check:** Review channel (`Organic_Search`, `Paid_Social`, `Referral_Partner`, `Affiliate_App`) and platform (`Android_App`, `iOS_App`, `Web_Portal`) slices for Simpson's paradox or localized `ITERATE`/`HOLD` signals.
- [ ] **Cohort Retention Verification:** Confirm `Activated_First_Txn` lift translates into durable `W1`, `W2`, and `W4` retention rather than low-intent first-transaction bonus farming.
- [ ] **Automated Decision Gate (`SHIP` / `ITERATE` / `HOLD`):** Enforce deterministic rollout classification via `evaluate_decision_gate`:
  - `SHIP`: Gradual ramp (`10% -> 50% -> 100%`) with 14-day post-launch holdout/monitoring check.
  - `ITERATE`: Retain control for underpowered/divergent slices (`Affiliate_App`), refine UX/KYC friction, and re-test.
  - `HOLD`: Roll back variant immediately if SRM fails, lift is negative, or KYC/churn guardrails breach.
- [ ] **Automated Reporting Archival:** Archive `data/experiment_readout.json`, `data/experiment_readout.csv`, and SQL mart snapshots for growth review and institutional auditability.
