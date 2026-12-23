"""Onboarding Funnel & A/B Acquisition Analytics Engine.

Deterministic, reproducible experimentation & funnel diagnostics pipeline:
  1. Synthetic user-level event dataset across Control vs. Variant, channels,
     platforms, and 8 weekly acquisition cohorts (2026-W40 .. 2026-W47)
  2. Monotonic multi-stage onboarding funnel & drop-off calculator
     (Install -> Signup -> KYC_Verified -> Activated_First_Txn)
  3. Weekly & monthly cohort retention tracking (W1, W2, W4)
  4. Two-proportion z-test, 95% confidence intervals, relative/absolute lift,
     sample-size/power calculation, and Sample Ratio Mismatch (SRM) chi-square check
  5. Guardrail evaluation and automated decision gate (SHIP / ITERATE / HOLD)
  6. Deterministic CSV & JSON experiment readout exports to data/

Supports numpy/pandas/scipy execution as well as a numerically equivalent
pure-Python math standard library fallback (--pure-python).
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass, field
import json
import math
from pathlib import Path
import random
from typing import Any, Literal, Sequence

try:
    import numpy as np
    import pandas as pd
    from scipy import stats as scipy_stats

    HAS_SCI_STACK = True
except ImportError:  # pragma: no cover - exercised in pure-Python fallback runs
    np = None  # type: ignore[assignment]
    pd = None  # type: ignore[assignment]
    scipy_stats = None  # type: ignore[assignment]
    HAS_SCI_STACK = False


DecisionAction = Literal["SHIP", "ITERATE", "HOLD"]

AS_OF_DATE = "2026-12-31"
DEFAULT_SEED = 42
FUNNEL_STAGES: tuple[str, ...] = ("Install", "Signup", "KYC_Verified", "Activated_First_Txn")
CHANNELS: tuple[str, ...] = ("Organic_Search", "Paid_Social", "Referral_Partner", "Affiliate_App")
CHANNEL_WEIGHTS: tuple[float, ...] = (0.35, 0.30, 0.25, 0.10)
PLATFORMS: tuple[str, ...] = ("Android_App", "iOS_App", "Web_Portal")
PLATFORM_WEIGHTS: tuple[float, ...] = (0.55, 0.25, 0.20)
COHORT_WEEKS: tuple[tuple[str, str, str], ...] = (
    ("2026-W40", "2026-10", "2026-10-05"),
    ("2026-W41", "2026-10", "2026-10-12"),
    ("2026-W42", "2026-10", "2026-10-19"),
    ("2026-W43", "2026-10", "2026-10-26"),
    ("2026-W44", "2026-11", "2026-11-02"),
    ("2026-W45", "2026-11", "2026-11-09"),
    ("2026-W46", "2026-11", "2026-11-16"),
    ("2026-W47", "2026-11", "2026-11-23"),
)


@dataclass(frozen=True)
class DecisionGateThresholds:
    """Configurable statistical and guardrail thresholds for SHIP / ITERATE / HOLD."""

    alpha: float = 0.05
    target_power: float = 0.80
    srm_alpha: float = 0.001
    expected_variant_share: float = 0.50
    mde_relative_lift: float = 0.15
    min_ship_relative_lift: float = 0.05
    max_kyc_reject_watch_delta_pp: float = 1.0
    max_kyc_reject_hold_delta_pp: float = 2.0
    max_early_churn_watch_delta_pp: float = 1.2
    max_early_churn_hold_delta_pp: float = 2.5


@dataclass(frozen=True)
class UserFunnelEvent:
    """Single user-level synthetic onboarding, experiment, and retention record."""

    user_id: str
    experiment_group: Literal["Control", "Variant"]
    cohort_week: str
    cohort_month: str
    signup_date: str
    acquisition_channel: str
    platform: str
    installed: int
    signed_up: int
    kyc_attempted: int
    kyc_rejected: int
    kyc_verified: int
    activated_first_txn: int
    retained_w1: int
    retained_w2: int
    retained_w4: int
    early_churn_w1: int


@dataclass(frozen=True)
class FunnelStageRow:
    """Stage conversion and drop-off metrics for a group or segment slice."""

    slice_type: str
    slice_name: str
    experiment_group: str
    stage_order: int
    stage_name: str
    stage_users: int
    install_base_users: int
    cumulative_conversion_rate: float
    step_conversion_rate: float
    step_dropoff_rate: float


@dataclass(frozen=True)
class CohortRetentionRow:
    """Weekly or monthly cohort activation and W1/W2/W4 retention summary."""

    granularity: Literal["WEEKLY", "MONTHLY"]
    cohort_id: str
    experiment_group: str
    installed_users: int
    activated_users: int
    activation_rate: float
    retained_w1_users: int
    retained_w2_users: int
    retained_w4_users: int
    w1_retention_rate: float
    w2_retention_rate: float
    w4_retention_rate: float


@dataclass(frozen=True)
class ExperimentReadoutRow:
    """Statistical readout, SRM, power, guardrails, and SHIP/ITERATE/HOLD gate."""

    slice_type: str
    slice_name: str
    control_users: int
    variant_users: int
    control_activated: int
    variant_activated: int
    control_rate: float
    variant_rate: float
    abs_lift: float
    rel_lift: float
    ci_lower: float
    ci_upper: float
    z_statistic: float
    z_pvalue: float
    required_sample_per_arm: int
    achieved_power: float
    srm_chi2: float
    srm_pvalue: float
    srm_passed: bool
    control_kyc_reject_rate: float
    variant_kyc_reject_rate: float
    kyc_reject_delta_pp: float
    control_early_churn_rate: float
    variant_early_churn_rate: float
    early_churn_delta_pp: float
    decision: DecisionAction
    decision_rationale: str


@dataclass
class FunnelAbResult:
    """Complete pipeline outputs returned by run_funnel_ab_pipeline."""

    as_of_date: str
    seed: int
    backend: str
    thresholds: DecisionGateThresholds
    events: list[UserFunnelEvent]
    funnel_stages: list[FunnelStageRow]
    cohort_retention: list[CohortRetentionRow]
    readouts: list[ExperimentReadoutRow]
    audit_payload: dict[str, Any]
    exported_files: dict[str, str] = field(default_factory=dict)


def _clamp(val: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, val))


def _norm_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _norm_ppf(p: float) -> float:
    """Acklam rational approximation for standard normal inverse CDF (0 < p < 1)."""
    if not (0.0 < p < 1.0):
        raise ValueError(f"Probability p must lie in (0, 1); got {p}")

    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    p_low = 0.02425
    p_high = 1.0 - p_low

    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if p <= p_high:
        q = p - 0.5
        r = q * q
        return (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
        ) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)

    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    )


def _add_days_iso(start_iso: str, offset_days: int) -> str:
    year, month, day = (int(p) for p in start_iso.split("-"))
    month_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    day += offset_days
    while day > month_days[month - 1]:
        day -= month_days[month - 1]
        month += 1
        if month > 12:
            month = 1
            year += 1
    return f"{year:04d}-{month:02d}-{day:02d}"


def _weighted_choice(rng: random.Random, options: Sequence[str], weights: Sequence[float]) -> str:
    roll = rng.random()
    cum = 0.0
    for opt, weight in zip(options, weights):
        cum += weight
        if roll <= cum:
            return opt
    return options[-1]


def generate_synthetic_funnel_events(
    users_per_cohort: int = 1500,
    seed: int = DEFAULT_SEED,
) -> list[UserFunnelEvent]:
    """Generate deterministic user-level onboarding, A/B assignment, and retention events."""
    rng = random.Random(seed)
    events: list[UserFunnelEvent] = []

    channel_base_mult = {
        "Organic_Search": 1.08,
        "Paid_Social": 0.94,
        "Referral_Partner": 1.12,
        "Affiliate_App": 0.80,
    }
    platform_base_mult = {
        "Android_App": 1.00,
        "iOS_App": 1.06,
        "Web_Portal": 0.90,
    }

    for cohort_idx, (cohort_week, cohort_month, start_date) in enumerate(COHORT_WEEKS):
        # Gentle temporal improvement across recent acquisition weeks.
        cohort_trend = 1.0 + 0.008 * cohort_idx
        for idx in range(users_per_cohort):
            seq_id = len(events) + 1
            user_id = f"USR-{cohort_week}-{seq_id:05d}"
            group: Literal["Control", "Variant"] = "Variant" if rng.random() < 0.50 else "Control"
            channel = _weighted_choice(rng, CHANNELS, CHANNEL_WEIGHTS)
            platform = _weighted_choice(rng, PLATFORMS, PLATFORM_WEIGHTS)
            signup_date = _add_days_iso(start_date, idx % 7)

            c_mult = channel_base_mult[channel]
            p_mult = platform_base_mult[platform]

            if channel == "Affiliate_App":
                # Smaller channel slice intentionally tuned for ITERATE (underpowered / watch KYC delta).
                signup_p = _clamp((0.64 if group == "Control" else 0.65) * c_mult * p_mult, 0.05, 0.96)
                kyc_att_p = 0.78 if group == "Control" else 0.79
                kyc_rej_p = 0.056 if group == "Control" else 0.070
                act_given_kyc_p = _clamp((0.44 if group == "Control" else 0.45) * cohort_trend, 0.05, 0.95)
            else:
                # Core channels where Variant guided progressive KYC + activation nudge yields ~40% overall lift.
                signup_p = _clamp((0.71 if group == "Control" else 0.795) * c_mult * p_mult, 0.05, 0.96)
                kyc_att_p = 0.82 if group == "Control" else 0.885
                kyc_rej_p = 0.044 if group == "Control" else 0.041
                act_given_kyc_p = _clamp((0.42 if group == "Control" else 0.478) * cohort_trend, 0.05, 0.95)

            installed = 1
            signed_up = 1 if rng.random() < signup_p else 0
            kyc_attempted = 1 if (signed_up == 1 and rng.random() < kyc_att_p) else 0
            kyc_rejected = 1 if (kyc_attempted == 1 and rng.random() < kyc_rej_p) else 0
            kyc_verified = 1 if (kyc_attempted == 1 and kyc_rejected == 0) else 0
            activated_first_txn = 1 if (kyc_verified == 1 and rng.random() < act_given_kyc_p) else 0

            retained_w1 = 0
            retained_w2 = 0
            retained_w4 = 0
            early_churn_w1 = 0
            if activated_first_txn == 1:
                w1_prob = (0.74 if group == "Control" else 0.76) * (0.94 if channel == "Affiliate_App" else 1.0)
                retained_w1 = 1 if rng.random() < _clamp(w1_prob, 0.1, 0.95) else 0
                early_churn_w1 = 1 - retained_w1
                if retained_w1 == 1:
                    w2_cond = 0.84 if group == "Control" else 0.855
                    retained_w2 = 1 if rng.random() < w2_cond else 0
                if retained_w2 == 1:
                    w4_cond = 0.82 if group == "Control" else 0.835
                    retained_w4 = 1 if rng.random() < w4_cond else 0

            events.append(
                UserFunnelEvent(
                    user_id=user_id,
                    experiment_group=group,
                    cohort_week=cohort_week,
                    cohort_month=cohort_month,
                    signup_date=signup_date,
                    acquisition_channel=channel,
                    platform=platform,
                    installed=installed,
                    signed_up=signed_up,
                    kyc_attempted=kyc_attempted,
                    kyc_rejected=kyc_rejected,
                    kyc_verified=kyc_verified,
                    activated_first_txn=activated_first_txn,
                    retained_w1=retained_w1,
                    retained_w2=retained_w2,
                    retained_w4=retained_w4,
                    early_churn_w1=early_churn_w1,
                )
            )
    return events


def compute_two_proportion_ztest(
    control_n: int,
    control_conv: int,
    variant_n: int,
    variant_conv: int,
    *,
    alpha: float = 0.05,
    target_power: float = 0.80,
    mde_relative_lift: float = 0.15,
    use_pure_python: bool = False,
) -> dict[str, float | int]:
    """Compute two-proportion z-test, 95% CI, required sample size, and achieved power."""
    if control_n <= 0 or variant_n <= 0:
        raise ValueError("Both Control and Variant sample counts must be positive")
    if not (0 <= control_conv <= control_n and 0 <= variant_conv <= variant_n):
        raise ValueError("Converted counts must lie within [0, sample_n]")

    p_c = control_conv / control_n
    p_v = variant_conv / variant_n
    abs_lift = p_v - p_c
    rel_lift = (abs_lift / p_c) if p_c > 0.0 else 0.0

    p_pool = (control_conv + variant_conv) / (control_n + variant_n)
    se_pool = math.sqrt(max(1e-18, p_pool * (1.0 - p_pool) * (1.0 / control_n + 1.0 / variant_n)))
    se_unpool = math.sqrt(max(1e-18, (p_c * (1.0 - p_c) / control_n) + (p_v * (1.0 - p_v) / variant_n)))

    z_stat = abs_lift / se_pool if se_pool > 0 else 0.0
    if not use_pure_python and HAS_SCI_STACK:
        p_value = float(2.0 * scipy_stats.norm.sf(abs(z_stat)))
        z_crit = float(scipy_stats.norm.ppf(1.0 - alpha / 2.0))
        z_beta = float(scipy_stats.norm.ppf(target_power))
        norm_cdf_fn = lambda val: float(scipy_stats.norm.cdf(val))
    else:
        p_value = 2.0 * _norm_sf(abs(z_stat))
        z_crit = _norm_ppf(1.0 - alpha / 2.0)
        z_beta = _norm_ppf(target_power)
        norm_cdf_fn = _norm_cdf

    ci_lower = abs_lift - z_crit * se_unpool
    ci_upper = abs_lift + z_crit * se_unpool

    # Minimum required sample size per arm for target MDE relative lift.
    p_target = _clamp(p_c * (1.0 + mde_relative_lift), 1e-6, 1.0 - 1e-6)
    p_bar = 0.5 * (p_c + p_target)
    delta_target = abs(p_target - p_c)
    if delta_target > 1e-9:
        num = z_crit * math.sqrt(2.0 * p_bar * (1.0 - p_bar)) + z_beta * math.sqrt(
            p_c * (1.0 - p_c) + p_target * (1.0 - p_target)
        )
        req_n = int(math.ceil((num / delta_target) ** 2))
    else:
        req_n = 0

    # Achieved statistical power at observed effect size and sample sizes.
    crit_delta = z_crit * se_pool
    achieved_power = _clamp(
        norm_cdf_fn((abs(abs_lift) - crit_delta) / se_unpool)
        + norm_cdf_fn((-abs(abs_lift) - crit_delta) / se_unpool),
        0.0,
        1.0,
    )

    return {
        "control_rate": p_c,
        "variant_rate": p_v,
        "abs_lift": abs_lift,
        "rel_lift": rel_lift,
        "ci_lower": ci_lower,
        "ci_upper": ci_upper,
        "z_statistic": z_stat,
        "z_pvalue": _clamp(p_value, 0.0, 1.0),
        "required_sample_per_arm": req_n,
        "achieved_power": achieved_power,
    }


def compute_srm_check(
    control_n: int,
    variant_n: int,
    expected_variant_share: float = 0.50,
    srm_alpha: float = 0.001,
    use_pure_python: bool = False,
) -> tuple[float, float, bool]:
    """Run Pearson chi-square goodness-of-fit Sample Ratio Mismatch (SRM) test."""
    total = control_n + variant_n
    if total <= 0:
        raise ValueError("Total assigned users must be positive for SRM check")
    exp_v = total * expected_variant_share
    exp_c = total * (1.0 - expected_variant_share)
    if exp_v <= 0 or exp_c <= 0:
        raise ValueError("Expected arm share must lie strictly in (0, 1)")

    if not use_pure_python and HAS_SCI_STACK:
        chi2_stat, p_val = scipy_stats.chisquare([control_n, variant_n], f_exp=[exp_c, exp_v])
        chi2_val = float(chi2_stat)
        p_val_f = _clamp(float(p_val), 0.0, 1.0)
    else:
        chi2_val = ((control_n - exp_c) ** 2) / exp_c + ((variant_n - exp_v) ** 2) / exp_v
        p_val_f = _clamp(math.erfc(math.sqrt(max(0.0, chi2_val) / 2.0)), 0.0, 1.0)

    return max(0.0, chi2_val), p_val_f, p_val_f >= srm_alpha


def evaluate_decision_gate(
    *,
    abs_lift: float,
    rel_lift: float,
    z_pvalue: float,
    achieved_power: float,
    srm_passed: bool,
    kyc_reject_delta_pp: float,
    early_churn_delta_pp: float,
    thresholds: DecisionGateThresholds,
) -> tuple[DecisionAction, str]:
    """Evaluate deterministic SHIP / ITERATE / HOLD decision gate."""
    hold_reasons: list[str] = []
    if not srm_passed:
        hold_reasons.append("SRM check failed (p < 0.001)")
    if (abs_lift < 0.0 and z_pvalue < thresholds.alpha) or rel_lift <= -0.02:
        hold_reasons.append(f"Negative activation lift ({rel_lift * 100:.1f}%)")
    if kyc_reject_delta_pp > thresholds.max_kyc_reject_hold_delta_pp:
        hold_reasons.append(f"KYC rejection spike (+{kyc_reject_delta_pp:.2f} pp)")
    if early_churn_delta_pp > thresholds.max_early_churn_hold_delta_pp:
        hold_reasons.append(f"Early W1 churn spike (+{early_churn_delta_pp:.2f} pp)")

    if hold_reasons:
        return "HOLD", "HOLD rollout: " + "; ".join(hold_reasons) + "."

    iterate_reasons: list[str] = []
    if z_pvalue >= thresholds.alpha:
        iterate_reasons.append(f"Not statistically significant (p={z_pvalue:.4f} >= {thresholds.alpha:.2f})")
    if rel_lift < thresholds.min_ship_relative_lift:
        iterate_reasons.append(f"Relative lift ({rel_lift * 100:.1f}%) below {thresholds.min_ship_relative_lift * 100:.1f}% threshold")
    if achieved_power < thresholds.target_power:
        iterate_reasons.append(f"Underpowered ({achieved_power * 100:.1f}% < {thresholds.target_power * 100:.0f}%)")
    if kyc_reject_delta_pp > thresholds.max_kyc_reject_watch_delta_pp:
        iterate_reasons.append(f"KYC rejection watch (+{kyc_reject_delta_pp:.2f} pp)")
    if early_churn_delta_pp > thresholds.max_early_churn_watch_delta_pp:
        iterate_reasons.append(f"Early W1 churn watch (+{early_churn_delta_pp:.2f} pp)")

    if iterate_reasons:
        return "ITERATE", "ITERATE variant: " + "; ".join(iterate_reasons) + "."

    return (
        "SHIP",
        f"SHIP Variant: +{rel_lift * 100:.1f}% rel lift (p={z_pvalue:.2e}), "
        f"power={achieved_power * 100:.1f}%, SRM & guardrails healthy.",
    )


def _summarize_funnel_slice(
    slice_type: str,
    slice_name: str,
    slice_events: Sequence[UserFunnelEvent],
) -> list[FunnelStageRow]:
    rows: list[FunnelStageRow] = []
    for group in ("Control", "Variant"):
        grp = [e for e in slice_events if e.experiment_group == group]
        install_cnt = len(grp)
        signup_cnt = sum(e.signed_up for e in grp)
        kyc_cnt = sum(e.kyc_verified for e in grp)
        act_cnt = sum(e.activated_first_txn for e in grp)
        counts = (install_cnt, signup_cnt, kyc_cnt, act_cnt)

        for idx, (stage_name, stage_cnt) in enumerate(zip(FUNNEL_STAGES, counts), start=1):
            prev_cnt = install_cnt if idx == 1 else counts[idx - 2]
            cum_rate = stage_cnt / install_cnt if install_cnt > 0 else 0.0
            step_rate = stage_cnt / prev_cnt if prev_cnt > 0 else 0.0
            drop_rate = 1.0 - step_rate if idx > 1 else 0.0
            rows.append(
                FunnelStageRow(
                    slice_type=slice_type,
                    slice_name=slice_name,
                    experiment_group=group,
                    stage_order=idx,
                    stage_name=stage_name,
                    stage_users=stage_cnt,
                    install_base_users=install_cnt,
                    cumulative_conversion_rate=round(cum_rate, 6),
                    step_conversion_rate=round(step_rate, 6),
                    step_dropoff_rate=round(drop_rate, 6),
                )
            )
    return rows


def _summarize_cohort_retention(events: Sequence[UserFunnelEvent]) -> list[CohortRetentionRow]:
    rows: list[CohortRetentionRow] = []
    cohort_specs: list[tuple[Literal["WEEKLY", "MONTHLY"], str, str]] = [
        ("WEEKLY", cw, cw) for cw, _, _ in COHORT_WEEKS
    ]
    months = sorted({cm for _, cm, _ in COHORT_WEEKS})
    cohort_specs.extend(("MONTHLY", cm, cm) for cm in months)

    for granularity, cohort_id, match_val in cohort_specs:
        for group in ("Control", "Variant"):
            subset = [
                e
                for e in events
                if e.experiment_group == group
                and ((e.cohort_week == match_val) if granularity == "WEEKLY" else (e.cohort_month == match_val))
            ]
            installed = len(subset)
            activated = sum(e.activated_first_txn for e in subset)
            w1_cnt = sum(e.retained_w1 for e in subset)
            w2_cnt = sum(e.retained_w2 for e in subset)
            w4_cnt = sum(e.retained_w4 for e in subset)
            rows.append(
                CohortRetentionRow(
                    granularity=granularity,
                    cohort_id=cohort_id,
                    experiment_group=group,
                    installed_users=installed,
                    activated_users=activated,
                    activation_rate=round(activated / installed, 6) if installed else 0.0,
                    retained_w1_users=w1_cnt,
                    retained_w2_users=w2_cnt,
                    retained_w4_users=w4_cnt,
                    w1_retention_rate=round(w1_cnt / activated, 6) if activated else 0.0,
                    w2_retention_rate=round(w2_cnt / activated, 6) if activated else 0.0,
                    w4_retention_rate=round(w4_cnt / activated, 6) if activated else 0.0,
                )
            )
    return rows


def _evaluate_experiment_slice(
    slice_type: str,
    slice_name: str,
    slice_events: Sequence[UserFunnelEvent],
    thresholds: DecisionGateThresholds,
    use_pure_python: bool,
) -> ExperimentReadoutRow:
    ctrl = [e for e in slice_events if e.experiment_group == "Control"]
    var = [e for e in slice_events if e.experiment_group == "Variant"]

    c_n, v_n = len(ctrl), len(var)
    c_act = sum(e.activated_first_txn for e in ctrl)
    v_act = sum(e.activated_first_txn for e in var)

    z_res = compute_two_proportion_ztest(
        control_n=c_n,
        control_conv=c_act,
        variant_n=v_n,
        variant_conv=v_act,
        alpha=thresholds.alpha,
        target_power=thresholds.target_power,
        mde_relative_lift=thresholds.mde_relative_lift,
        use_pure_python=use_pure_python,
    )
    srm_chi2, srm_p, srm_ok = compute_srm_check(
        control_n=c_n,
        variant_n=v_n,
        expected_variant_share=thresholds.expected_variant_share,
        srm_alpha=thresholds.srm_alpha,
        use_pure_python=use_pure_python,
    )

    c_kyc_att = sum(e.kyc_attempted for e in ctrl)
    v_kyc_att = sum(e.kyc_attempted for e in var)
    c_kyc_rej_rate = sum(e.kyc_rejected for e in ctrl) / c_kyc_att if c_kyc_att else 0.0
    v_kyc_rej_rate = sum(e.kyc_rejected for e in var) / v_kyc_att if v_kyc_att else 0.0
    kyc_rej_delta_pp = (v_kyc_rej_rate - c_kyc_rej_rate) * 100.0

    c_churn_rate = sum(e.early_churn_w1 for e in ctrl) / c_act if c_act else 0.0
    v_churn_rate = sum(e.early_churn_w1 for e in var) / v_act if v_act else 0.0
    churn_delta_pp = (v_churn_rate - c_churn_rate) * 100.0

    decision, rationale = evaluate_decision_gate(
        abs_lift=float(z_res["abs_lift"]),
        rel_lift=float(z_res["rel_lift"]),
        z_pvalue=float(z_res["z_pvalue"]),
        achieved_power=float(z_res["achieved_power"]),
        srm_passed=srm_ok,
        kyc_reject_delta_pp=kyc_rej_delta_pp,
        early_churn_delta_pp=churn_delta_pp,
        thresholds=thresholds,
    )

    return ExperimentReadoutRow(
        slice_type=slice_type,
        slice_name=slice_name,
        control_users=c_n,
        variant_users=v_n,
        control_activated=c_act,
        variant_activated=v_act,
        control_rate=round(float(z_res["control_rate"]), 6),
        variant_rate=round(float(z_res["variant_rate"]), 6),
        abs_lift=round(float(z_res["abs_lift"]), 6),
        rel_lift=round(float(z_res["rel_lift"]), 6),
        ci_lower=round(float(z_res["ci_lower"]), 6),
        ci_upper=round(float(z_res["ci_upper"]), 6),
        z_statistic=round(float(z_res["z_statistic"]), 4),
        z_pvalue=round(float(z_res["z_pvalue"]), 10),
        required_sample_per_arm=int(z_res["required_sample_per_arm"]),
        achieved_power=round(float(z_res["achieved_power"]), 6),
        srm_chi2=round(srm_chi2, 4),
        srm_pvalue=round(srm_p, 6),
        srm_passed=srm_ok,
        control_kyc_reject_rate=round(c_kyc_rej_rate, 6),
        variant_kyc_reject_rate=round(v_kyc_rej_rate, 6),
        kyc_reject_delta_pp=round(kyc_rej_delta_pp, 4),
        control_early_churn_rate=round(c_churn_rate, 6),
        variant_early_churn_rate=round(v_churn_rate, 6),
        early_churn_delta_pp=round(churn_delta_pp, 4),
        decision=decision,
        decision_rationale=rationale,
    )


def _write_csv(path: Path, fieldnames: Sequence[str], rows: Sequence[dict[str, Any]], use_pure_python: bool) -> None:
    if not use_pure_python and HAS_SCI_STACK:
        frame = pd.DataFrame(rows, columns=fieldnames)
        frame.to_csv(path, index=False, lineterminator="\n")
        return

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _export_outputs(result: FunnelAbResult, output_dir: Path, use_pure_python: bool) -> dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "user_funnel_events": output_dir / "user_funnel_events.csv",
        "funnel_stage_summary": output_dir / "funnel_stage_summary.csv",
        "cohort_retention_summary": output_dir / "cohort_retention_summary.csv",
        "experiment_readout_csv": output_dir / "experiment_readout.csv",
        "experiment_readout_json": output_dir / "experiment_readout.json",
    }

    _write_csv(
        paths["user_funnel_events"],
        list(UserFunnelEvent.__dataclass_fields__.keys()),
        [asdict(e) for e in result.events],
        use_pure_python,
    )
    _write_csv(
        paths["funnel_stage_summary"],
        list(FunnelStageRow.__dataclass_fields__.keys()),
        [asdict(s) for s in result.funnel_stages],
        use_pure_python,
    )
    _write_csv(
        paths["cohort_retention_summary"],
        list(CohortRetentionRow.__dataclass_fields__.keys()),
        [asdict(c) for c in result.cohort_retention],
        use_pure_python,
    )
    _write_csv(
        paths["experiment_readout_csv"],
        list(ExperimentReadoutRow.__dataclass_fields__.keys()),
        [asdict(r) for r in result.readouts],
        use_pure_python,
    )
    paths["experiment_readout_json"].write_text(
        json.dumps(result.audit_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {k: str(v) for k, v in paths.items()}


def run_funnel_ab_pipeline(
    users_per_cohort: int = 1500,
    seed: int = DEFAULT_SEED,
    output_dir: Path | None = Path("data"),
    thresholds: DecisionGateThresholds | None = None,
    pure_python: bool = False,
) -> FunnelAbResult:
    """Execute end-to-end onboarding funnel, cohort retention, and A/B readout pipeline."""
    use_pure_python = pure_python or not HAS_SCI_STACK
    active_thresholds = thresholds or DecisionGateThresholds()
    events = generate_synthetic_funnel_events(users_per_cohort=users_per_cohort, seed=seed)

    funnel_stages: list[FunnelStageRow] = []
    funnel_stages.extend(_summarize_funnel_slice("OVERALL", "ALL_USERS", events))
    for channel in CHANNELS:
        ch_events = [e for e in events if e.acquisition_channel == channel]
        funnel_stages.extend(_summarize_funnel_slice("CHANNEL", channel, ch_events))
    for platform in PLATFORMS:
        pl_events = [e for e in events if e.platform == platform]
        funnel_stages.extend(_summarize_funnel_slice("PLATFORM", platform, pl_events))

    cohort_retention = _summarize_cohort_retention(events)

    readouts: list[ExperimentReadoutRow] = [
        _evaluate_experiment_slice("OVERALL", "ALL_USERS", events, active_thresholds, use_pure_python)
    ]
    for channel in CHANNELS:
        ch_events = [e for e in events if e.acquisition_channel == channel]
        readouts.append(_evaluate_experiment_slice("CHANNEL", channel, ch_events, active_thresholds, use_pure_python))
    for platform in PLATFORMS:
        pl_events = [e for e in events if e.platform == platform]
        readouts.append(_evaluate_experiment_slice("PLATFORM", platform, pl_events, active_thresholds, use_pure_python))

    overall_readout = readouts[0]
    backend_name = "pure-python" if use_pure_python else "numpy-pandas-scipy"
    audit_payload: dict[str, Any] = {
        "metadata": {
            "pipeline": "Onboarding Funnel & A/B Acquisition Analytics",
            "author": "Devendra Singh Rajawat (devendrasinghr284)",
            "consulting_practice": "Pinkraj Dev Consultancy Services Pvt. Ltd.",
            "as_of_date": AS_OF_DATE,
            "seed": seed,
            "backend": backend_name,
            "total_users": len(events),
            "overall_decision": overall_readout.decision,
        },
        "thresholds": asdict(active_thresholds),
        "overall_readout": asdict(overall_readout),
        "slice_readouts": [asdict(r) for r in readouts[1:]],
        "overall_funnel": [asdict(s) for s in funnel_stages if s.slice_type == "OVERALL"],
        "monthly_cohort_retention": [asdict(c) for c in cohort_retention if c.granularity == "MONTHLY"],
    }

    result = FunnelAbResult(
        as_of_date=AS_OF_DATE,
        seed=seed,
        backend=backend_name,
        thresholds=active_thresholds,
        events=events,
        funnel_stages=funnel_stages,
        cohort_retention=cohort_retention,
        readouts=readouts,
        audit_payload=audit_payload,
    )

    if output_dir is not None:
        result.exported_files = _export_outputs(result, output_dir, use_pure_python=use_pure_python)

    return result


def render_ascii_readout(result: FunnelAbResult) -> str:
    """Render pure-ASCII experiment readout and funnel conversion summary."""
    overall_funnel = [s for s in result.funnel_stages if s.slice_type == "OVERALL"]
    lines = [
        "=" * 112,
        f"ONBOARDING FUNNEL & A/B ACQUISITION READOUT | As-Of: {result.as_of_date} | Seed: {result.seed} | Backend: {result.backend}",
        "=" * 112,
        "OVERALL FUNNEL STAGE CONVERSION (Control vs Variant):",
        f"{'Group':<9} {'Stage':<22} {'Users':>7} {'Base':>7} {'CumConv%':>9} {'StepConv%':>10} {'DropOff%':>9}",
        "-" * 112,
    ]
    for s in overall_funnel:
        lines.append(
            f"{s.experiment_group:<9} {s.stage_name:<22} {s.stage_users:>7d} {s.install_base_users:>7d} "
            f"{s.cumulative_conversion_rate * 100:>8.2f}% {s.step_conversion_rate * 100:>9.2f}% {s.step_dropoff_rate * 100:>8.2f}%"
        )

    lines.extend(
        [
            "-" * 112,
            "EXPERIMENT STATISTICAL READOUT & DECISION GATES:",
            f"{'Slice':<18} {'Ctrl%':>7} {'Var%':>7} {'AbsLift':>8} {'RelLift':>8} {'p-value':>11} {'Power':>7} {'SRM_p':>7} {'Gate':<8}",
            "-" * 112,
        ]
    )
    for r in result.readouts:
        lines.append(
            f"{r.slice_name:<18} {r.control_rate * 100:>6.2f}% {r.variant_rate * 100:>6.2f}% "
            f"{r.abs_lift * 100:>+7.2f}% {r.rel_lift * 100:>+7.1f}% {r.z_pvalue:>11.2e} "
            f"{r.achieved_power * 100:>6.1f}% {r.srm_pvalue:>7.4f} {r.decision:<8}"
        )
    lines.append("=" * 112)
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Onboarding Funnel & A/B Acquisition Analytics Engine")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Deterministic PRNG seed (default: 42)")
    parser.add_argument("--users-per-cohort", type=int, default=1500, help="Users per weekly cohort (default: 1500)")
    parser.add_argument("--output-dir", type=Path, default=Path("data"), help="Directory for CSV/JSON outputs")
    parser.add_argument(
        "--pure-python",
        action="store_true",
        help="Force pure-Python math fallback even when numpy/pandas/scipy are installed",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    result = run_funnel_ab_pipeline(
        users_per_cohort=args.users_per_cohort,
        seed=args.seed,
        output_dir=args.output_dir,
        pure_python=args.pure_python,
    )
    print(render_ascii_readout(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
