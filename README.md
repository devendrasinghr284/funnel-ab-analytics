# Onboarding Funnel & A/B Acquisition Analytics (`funnel-ab-analytics`)

An end-to-end, deterministic **Product & Growth Analytics** experimentation and funnel diagnostic engine—combining multi-stage onboarding funnel tracking (`Install -> Signup -> KYC_Verified -> Activated_First_Txn`), weekly & monthly cohort retention, **two-proportion $z$-tests**, **Sample Ratio Mismatch (SRM)** checks, statistical power sizing, and automated **`SHIP` / `ITERATE` / `HOLD`** rollout gating.

**Author:** Devendra Singh Rajawat ([GitHub: `devendrasinghr284`](https://github.com/devendrasinghr284))  
**Practice:** Pinkraj Dev Consultancy Services Pvt. Ltd.  
**License:** [MIT](LICENSE)

---

## Architecture

```mermaid
flowchart LR
    A["Synthetic User Event Generator<br/>(12,000 Users, 8 Cohorts, Seed=42)"] --> B["ANSI SQL Funnel & Cohort Mart<br/>(sql/funnel_and_cohort_mart.sql)"]
    A --> C["Funnel Conversion & Drop-Off Engine<br/>(Install -> Signup -> KYC -> First Txn)"]
    A --> D["Weekly & Monthly Retention Engine<br/>(W1 / W2 / W4 Cohort Retention)"]
    A --> E["Statistical Experimentation Engine<br/>(2-Prop Z-Test, 95% CI, Power, SRM Chi2)"]
    C --> F["Automated Decision Gate<br/>(SHIP / ITERATE / HOLD + Guardrails)"]
    D --> F
    E --> F
    F --> G["BI & Audit Exports (data/)<br/>CSV Readouts & JSON Executive Pack"]
```

### Key Business & Analytical Capabilities
1. **End-to-End Funnel Diagnostics (`src/ab_funnel_analysis.py`):** Quantifies cumulative and step-to-step conversion & drop-off across `Control` vs. `Variant` overall, by acquisition channel (`Organic_Search`, `Paid_Social`, `Referral_Partner`, `Affiliate_App`), and by platform (`Android_App`, `iOS_App`, `Web_Portal`).
2. **Statistical Rigor & Guardrails:** Evaluates pooled two-proportion $z$-tests, unpooled 95% confidence intervals, required sample size & achieved statistical power, Pearson $\chi^2$ Sample Ratio Mismatch (`SRM`), and compliance/retention guardrails (`KYC Rejection Rate`, `Early W1 Churn`).
3. **Portable ANSI SQL Warehouse Mart (`sql/funnel_and_cohort_mart.sql`):** Vendor-neutral SQL CTE queries driving automated funnel drop-off, channel breakdown, and weekly/monthly retention tables (~80% reduction in manual reporting preparation).
4. **Dual Execution Backend:** Runs natively with `numpy`, `pandas`, and `scipy`, and includes a numerically identical `--pure-python` (`math`) fallback for zero-dependency verification.

---

## Repository Structure

```text
funnel-ab-analytics/
├── .github/workflows/ci.yml           # Python 3.11 CI: pure-Python smoke check, full run & pytest -q
├── AGENTS.md                          # Repo invariants (synthetic-only, determinism, funnel & SRM bounds)
├── LICENSE                            # MIT License
├── README.md                          # Architecture, setup, verified readout & documentation links
├── pyproject.toml                     # Package metadata & pytest configuration
├── requirements.txt                   # Minimal dependencies (numpy, pandas, scipy, pytest)
├── docs/
│   ├── case-brief.md                  # Problem framing, North Star/guardrails, readout memo & BI notes
│   └── experimentation-checklist.md   # Pre-launch, SRM/no-peeking & post-launch rollout governance
├── sql/
│   └── funnel_and_cohort_mart.sql     # Portable ANSI SQL CTE mart (drop-offs, channels, weekly/monthly cohorts)
├── src/
│   ├── __init__.py
│   └── ab_funnel_analysis.py          # Synthetic generator, z-test/SRM/power engine, gating & CLI
├── data/                              # Deterministic CSV & JSON outputs (seed=42)
│   ├── user_funnel_events.csv
│   ├── funnel_stage_summary.csv
│   ├── cohort_retention_summary.csv
│   ├── experiment_readout.csv
│   └── experiment_readout.json
└── tests/
    └── test_ab_funnel.py              # pytest unit, monotonicity, SRM, gating, dual-backend & SQL parity suite
```

---

## Setup & Quick Start

### 1. Standard Setup (`numpy`, `pandas`, `scipy`, `pytest`)
```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python src/ab_funnel_analysis.py
pytest -q
```

### 2. Zero-Dependency Pure-Python Fallback
```bash
python src/ab_funnel_analysis.py --pure-python
```

### 3. CLI Options
```bash
python src/ab_funnel_analysis.py --seed 42 --users-per-cohort 1500 --output-dir data
```

---

## Sample Experiment Readout (`Seed: 42`, `As-Of: 2026-12-31`, `N = 12,000`)

### 1. Overall Onboarding Funnel Conversion (`Control` vs. `Variant`)

| Group | Stage | Users | Base | Cumulative Conv % | Step Conv % | Step Drop-Off % |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| `Control` | `Install` | 6,024 | 6,024 | 100.00% | 100.00% | 0.00% |
| `Control` | `Signup` | 4,301 | 6,024 | 71.40% | 71.40% | 28.60% |
| `Control` | `KYC_Verified` | 3,370 | 6,024 | 55.94% | 78.35% | 21.65% |
| `Control` | `Activated_First_Txn` | 1,459 | 6,024 | **24.22%** | 43.29% | 56.71% |
| `Variant` | `Install` | 5,976 | 5,976 | 100.00% | 100.00% | 0.00% |
| `Variant` | `Signup` | 4,768 | 5,976 | 79.79% | 79.79% | 20.21% |
| `Variant` | `KYC_Verified` | 4,015 | 5,976 | 67.19% | 84.21% | 15.79% |
| `Variant` | `Activated_First_Txn` | 2,020 | 5,976 | **33.80%** | 50.31% | 49.69% |

### 2. A/B Statistical Readout & Decision Gates (`data/experiment_readout.csv`)

| Slice | Control % | Variant % | Abs Lift | Rel Lift | p-value | Power | SRM p-val | Gate |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **`ALL_USERS`** | **24.22%** | **33.80%** | **+9.58%** | **+39.6%** | **6.05e-31** | **100.0%** | **0.6613** | **`SHIP`** |
| `Organic_Search` | 25.31% | 36.77% | +11.45% | +45.2% | 1.68e-15 | 100.0% | 0.7677 | `SHIP` |
| `Paid_Social` | 23.93% | 31.06% | +7.13% | +29.8% | 1.36e-06 | 99.8% | 0.6553 | `SHIP` |
| `Referral_Partner` | 27.10% | 38.81% | +11.71% | +43.2% | 1.02e-11 | 100.0% | 0.9854 | `SHIP` |
| `Affiliate_App` | 14.38% | 19.70% | +5.33% | +37.0% | 1.33e-02 | 69.7% | 0.9316 | `ITERATE` |
| `Android_App` | 23.27% | 32.99% | +9.72% | +41.8% | 1.91e-18 | 100.0% | 0.1871 | `SHIP` |
| `iOS_App` | 27.04% | 38.54% | +11.50% | +42.5% | 1.55e-11 | 100.0% | 0.2232 | `SHIP` |
| `Web_Portal` | 23.19% | 30.07% | +6.88% | +29.7% | 1.37e-04 | 96.8% | 0.0722 | `SHIP` |

### 3. Guardrail & Monthly Retention Verification (`data/cohort_retention_summary.csv`)
- **Compliance & Early Churn Guardrails (`ALL_USERS`):** `KYC Rejection Rate` improved from `4.37%` (`Control`) to `3.81%` (`Variant`, `-0.56 pp`), and `Early W1 Churn` improved from `27.90%` to `22.87%` (`-5.02 pp`).
- **Monthly Cohort Retention (`W1 / W2 / W4`):** `2026-10` improved across `W1` (`74.31% -> 76.82%`), `W2` (`61.97% -> 66.07%`), and `W4` (`51.23% -> 55.12%`); `2026-11` improved across `W1` (`70.13% -> 77.44%`), `W2` (`59.22% -> 66.60%`), and `W4` (`47.92% -> 55.37%`).

---

## Documentation, SQL & Test Links
- [Executive Case Brief](docs/case-brief.md) — Hypothesis, North Star & guardrails, readout memo, and automated BI reporting workflow.
- [A/B Experimentation Governance Checklist](docs/experimentation-checklist.md) — Pre-launch power/randomization checks, SRM & no-peeking discipline, and staged rollout checklist.
- [ANSI SQL Funnel & Cohort Mart](sql/funnel_and_cohort_mart.sql) — Vendor-neutral CTE queries for stage drop-offs, channels, and weekly/monthly retention.
- [Analytics Engine](src/ab_funnel_analysis.py) — Modular Python implementation with `scipy` and pure-Python `math` parity.
- [Automated Test Suite](tests/test_ab_funnel.py) — `pytest` coverage for monotonicity, $z$-test/SRM bounds, decision gates, dual-backend parity, and SQLite SQL parity.
- [Repository Invariants (`AGENTS.md`)](AGENTS.md) & [CI Workflow (`.github/workflows/ci.yml`)](.github/workflows/ci.yml).
