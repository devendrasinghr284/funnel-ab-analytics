# Executive Case Brief — Onboarding Funnel & A/B Acquisition Analytics

**Author:** Devendra Singh Rajawat (`devendrasinghr284`)  
**Practice:** Pinkraj Dev Consultancy Services Pvt. Ltd.  
**Domain:** Product & Growth Analytics · Experimentation Governance · Automated BI Reporting

---

## 1. Business Problem & Growth Context

Digital lending, payments, and wealth platforms invest heavily in top-of-funnel acquisition across `Organic_Search`, `Paid_Social`, `Referral_Partner`, and `Affiliate_App` channels. However, raw app installs rarely convert uniformly into revenue-generating customers due to steep drop-offs across **Signup**, **KYC Verification**, and **First Transaction Activation**.

Two recurring operational bottlenecks slow growth teams:
1. **Unstructured Experimentation:** Feature teams launch onboarding nudges without Sample Ratio Mismatch (`SRM`) checks, statistical power sizing, or downstream retention/compliance guardrails—risking false positives or risky low-intent signups.
2. **Manual Reporting Overhead:** Analysts spend hours every week exporting raw event logs and manually stitching funnel drop-off slides and cohort retention spreadsheets. By standardizing an ANSI SQL mart (`sql/funnel_and_cohort_mart.sql`) paired with an automated Python readout engine (`src/ab_funnel_analysis.py`), teams achieve roughly an **80% reduction in manual reporting effort** while cutting decision cycle times.

---

## 2. Hypothesis, North Star & Guardrail Metrics

### Experiment Hypothesis (`EXP_ONBOARD_NUDGE_V2`)
Replacing a single long-form registration and generic KYC upload flow (**`Control`**) with progressive signup steps, instant OCR document guidance, and contextual first-transaction activation nudges (**`Variant`**) will reduce mid-funnel friction and drive a **`~40%` relative increase in `Activated_First_Txn`** without degrading KYC compliance quality or W1 retention.

### Metric Hierarchy

| Role | Metric | Definition & Formula | Target / Guardrail Rule |
| :--- | :--- | :--- | :--- |
| **North Star (Primary)** | `Activated_First_Txn` Rate | `activated_first_txn / installed` | Statistically significant positive lift (`p < 0.05`), `power >= 80%`, `rel_lift >= 5%` |
| **Intermediate Funnel** | `Signup` & `KYC_Verified` Step Conversion | Step-to-step conversion & drop-off % | Diagnose exact bottleneck eliminated (`28.60% -> 20.21%` Signup drop-off; `21.65% -> 15.79%` KYC drop-off) |
| **Quality Guardrail 1** | `KYC Rejection Rate` | `kyc_rejected / kyc_attempted` | `HOLD` if Variant delta `> +2.0 pp`; `ITERATE` watch if `> +1.0 pp` |
| **Quality Guardrail 2** | `Early W1 Churn Rate` | `1 - retained_w1` among activated users | `HOLD` if Variant delta `> +2.5 pp`; `ITERATE` watch if `> +1.2 pp` |
| **Randomization Integrity** | `SRM Chi-Square p-value` | $\chi^2$ against 50/50 split | Hard `HOLD` if `srm_pvalue < 0.001` |

---

## 3. Experiment Readout Memo (`Seed: 42`, `N = 12,000 Users`)

### Executive Recommendation: **`SHIP` Overall (`ALL_USERS`) — `ITERATE` `Affiliate_App`**

- **Primary Acquisition Impact:** Variant lifted end-to-end activation from **`24.22%` (`1,459 / 6,024`) to `33.80%` (`2,020 / 5,976`)**—an absolute gain of **`+9.58 pp` (`95% CI: +7.97% to +11.20%`)** and **`+39.6%` relative customer acquisition lift** (`z = 11.57`, `p = 6.05e-31`, `achieved_power = 100.0%`).
- **Randomization & Guardrail Health:** Traffic split was balanced (`6,024 Control` vs `5,976 Variant`, `SRM p = 0.6613`). Both compliance and retention guardrails improved under Variant: `KYC Rejection Rate` moved from **`4.37%` to `3.81%` (`-0.56 pp`)** and `Early W1 Churn` improved from **`27.90%` to `22.87%` (`-5.02 pp`)**.
- **Cohort Retention Durability:** Monthly retention confirms durable gains across both `2026-10` (`W4: 51.23% -> 55.12%`) and `2026-11` (`W4: 47.92% -> 55.37%`) cohorts.
- **Segmented Exception (`Affiliate_App`):** While directional (`14.38% -> 19.70%`, `+37.0%` rel lift, `p = 0.0133`), `Affiliate_App` (`N = 1,221`) achieved `69.7%` statistical power (`< 80%` threshold) and exhibited higher baseline/variant KYC rejection (`3.98% -> 4.72%`). Decision gate routes `Affiliate_App` to **`ITERATE`** for targeted partner landing-page tuning rather than blind global inclusion.

---

## 4. Automated BI Reporting Workflow (~80% Effort Reduction)

1. **Warehouse Mart (`sql/funnel_and_cohort_mart.sql`):** Materializes standardized CTE views for stage drop-offs, channel metrics, and weekly/monthly cohorts without ad-hoc spreadsheet joins.
2. **Scheduled Readout Engine (`src/ab_funnel_analysis.py`):** Computes z-tests, CIs, power, SRM checks, and deterministic `SHIP`/`ITERATE`/`HOLD` classifications in seconds.
3. **Immutable JSON/CSV Packs (`data/`):** Feeds Looker/Tableau/Power BI executive dashboards directly from `data/experiment_readout.json` and `data/cohort_retention_summary.csv`, eliminating weekly manual cut-and-paste reconciliation.
