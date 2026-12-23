"""Automated pytest suite for funnel-ab-analytics."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sqlite3

import pytest

from src.ab_funnel_analysis import (
    CHANNELS,
    COHORT_WEEKS,
    FUNNEL_STAGES,
    HAS_SCI_STACK,
    PLATFORMS,
    DecisionGateThresholds,
    compute_srm_check,
    compute_two_proportion_ztest,
    evaluate_decision_gate,
    main,
    run_funnel_ab_pipeline,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
SQL_MART_PATH = REPO_ROOT / "sql" / "funnel_and_cohort_mart.sql"


def _parse_sql_marts(sql_path: Path) -> dict[str, str]:
    text = sql_path.read_text(encoding="utf-8")
    marts: dict[str, str] = {}
    current_name: str | None = None
    buffer: list[str] = []

    for line in text.splitlines():
        if line.startswith("-- MART_QUERY:"):
            if current_name is not None:
                marts[current_name] = "\n".join(buffer).strip().rstrip(";")
            current_name = line.split(":", 1)[1].strip()
            buffer = []
        elif current_name is not None:
            buffer.append(line)

    if current_name is not None:
        marts[current_name] = "\n".join(buffer).strip().rstrip(";")
    return marts


def test_determinism_and_seed_sensitivity(tmp_path: Path) -> None:
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    res_a = run_funnel_ab_pipeline(seed=42, output_dir=dir_a)
    res_b = run_funnel_ab_pipeline(seed=42, output_dir=dir_b)
    res_other = run_funnel_ab_pipeline(seed=99, output_dir=None)

    assert res_a.events == res_b.events
    assert res_a.readouts == res_b.readouts
    assert (dir_a / "experiment_readout.json").read_text(encoding="utf-8") == (
        dir_b / "experiment_readout.json"
    ).read_text(encoding="utf-8")
    assert (dir_a / "experiment_readout.csv").read_text(encoding="utf-8") == (
        dir_b / "experiment_readout.csv"
    ).read_text(encoding="utf-8")

    assert res_a.readouts[0].control_activated != res_other.readouts[0].control_activated or (
        res_a.readouts[0].variant_activated != res_other.readouts[0].variant_activated
    )


def test_funnel_monotonicity_and_rate_bounds() -> None:
    result = run_funnel_ab_pipeline(seed=42, output_dir=None)

    for event in result.events:
        assert event.installed == 1
        assert event.installed >= event.signed_up >= event.kyc_attempted >= event.kyc_verified >= event.activated_first_txn >= 0
        assert event.activated_first_txn >= event.retained_w1 >= event.retained_w2 >= event.retained_w4 >= 0
        if event.kyc_rejected == 1:
            assert event.kyc_verified == 0

    grouped_stages: dict[tuple[str, str, str], list[int]] = {}
    for s in result.funnel_stages:
        assert 0.0 <= s.cumulative_conversion_rate <= 1.0
        assert 0.0 <= s.step_conversion_rate <= 1.0
        assert 0.0 <= s.step_dropoff_rate <= 1.0
        grouped_stages.setdefault((s.slice_type, s.slice_name, s.experiment_group), []).append(s.stage_users)

    for key, counts in grouped_stages.items():
        assert len(counts) == len(FUNNEL_STAGES)
        assert counts[0] >= counts[1] >= counts[2] >= counts[3] >= 0, f"Monotonicity violated on {key}"


def test_ztest_pvalue_ci_and_srm_detection() -> None:
    # Known exact proportions test.
    z_out = compute_two_proportion_ztest(
        control_n=5000,
        control_conv=1000,
        variant_n=5000,
        variant_conv=1400,
        use_pure_python=False,
    )
    assert z_out["control_rate"] == pytest.approx(0.20)
    assert z_out["variant_rate"] == pytest.approx(0.28)
    assert z_out["abs_lift"] == pytest.approx(0.08)
    assert z_out["rel_lift"] == pytest.approx(0.40)
    assert float(z_out["ci_lower"]) < float(z_out["abs_lift"]) < float(z_out["ci_upper"])
    assert 0.0 <= float(z_out["z_pvalue"]) < 1e-10
    assert 0.0 <= float(z_out["achieved_power"]) <= 1.0

    # SRM detection checks.
    chi2_ok, p_ok, passed_ok = compute_srm_check(5020, 4980, expected_variant_share=0.50)
    assert chi2_ok >= 0.0
    assert 0.0 <= p_ok <= 1.0
    assert passed_ok is True

    chi2_bad, p_bad, passed_bad = compute_srm_check(5500, 4500, expected_variant_share=0.50)
    assert chi2_bad > 50.0
    assert p_bad < 0.001
    assert passed_bad is False


def test_deterministic_decision_gate_ship_iterate_hold() -> None:
    thresholds = DecisionGateThresholds()
    result = run_funnel_ab_pipeline(seed=42, output_dir=None, thresholds=thresholds)
    by_slice = {r.slice_name: r for r in result.readouts}

    assert by_slice["ALL_USERS"].decision == "SHIP"
    assert 0.35 <= by_slice["ALL_USERS"].rel_lift <= 0.45
    assert by_slice["ALL_USERS"].srm_passed is True
    assert by_slice["Affiliate_App"].decision == "ITERATE"

    # Unit checks for HOLD conditions: SRM failure, negative lift, KYC rejection spike, churn spike.
    assert evaluate_decision_gate(
        abs_lift=0.09,
        rel_lift=0.40,
        z_pvalue=1e-10,
        achieved_power=0.99,
        srm_passed=False,
        kyc_reject_delta_pp=0.0,
        early_churn_delta_pp=0.0,
        thresholds=thresholds,
    )[0] == "HOLD"

    assert evaluate_decision_gate(
        abs_lift=-0.04,
        rel_lift=-0.15,
        z_pvalue=0.001,
        achieved_power=0.90,
        srm_passed=True,
        kyc_reject_delta_pp=0.0,
        early_churn_delta_pp=0.0,
        thresholds=thresholds,
    )[0] == "HOLD"

    assert evaluate_decision_gate(
        abs_lift=0.09,
        rel_lift=0.40,
        z_pvalue=1e-10,
        achieved_power=0.99,
        srm_passed=True,
        kyc_reject_delta_pp=2.5,
        early_churn_delta_pp=0.0,
        thresholds=thresholds,
    )[0] == "HOLD"

    assert evaluate_decision_gate(
        abs_lift=0.09,
        rel_lift=0.40,
        z_pvalue=1e-10,
        achieved_power=0.99,
        srm_passed=True,
        kyc_reject_delta_pp=0.0,
        early_churn_delta_pp=3.0,
        thresholds=thresholds,
    )[0] == "HOLD"

    # Unit check for ITERATE on non-significant p-value.
    assert evaluate_decision_gate(
        abs_lift=0.015,
        rel_lift=0.06,
        z_pvalue=0.22,
        achieved_power=0.45,
        srm_passed=True,
        kyc_reject_delta_pp=0.1,
        early_churn_delta_pp=0.1,
        thresholds=thresholds,
    )[0] == "ITERATE"


@pytest.mark.skipif(not HAS_SCI_STACK, reason="Scientific stack not installed in current interpreter")
def test_pure_python_and_sci_stack_parity() -> None:
    sci_res = run_funnel_ab_pipeline(seed=42, output_dir=None, pure_python=False)
    py_res = run_funnel_ab_pipeline(seed=42, output_dir=None, pure_python=True)

    assert sci_res.backend == "numpy-pandas-scipy"
    assert py_res.backend == "pure-python"
    assert len(sci_res.readouts) == len(py_res.readouts)

    for left, right in zip(sci_res.readouts, py_res.readouts):
        assert left.decision == right.decision
        assert left.srm_passed == right.srm_passed
        assert left.control_rate == pytest.approx(right.control_rate, abs=1e-9)
        assert left.variant_rate == pytest.approx(right.variant_rate, abs=1e-9)
        assert left.abs_lift == pytest.approx(right.abs_lift, abs=1e-9)
        assert left.ci_lower == pytest.approx(right.ci_lower, abs=1e-6)
        assert left.ci_upper == pytest.approx(right.ci_upper, abs=1e-6)
        assert left.z_pvalue == pytest.approx(right.z_pvalue, abs=1e-7)
        assert left.achieved_power == pytest.approx(right.achieved_power, abs=1e-6)
        assert left.srm_pvalue == pytest.approx(right.srm_pvalue, abs=1e-6)


def test_sql_mart_parity_with_sqlite(tmp_path: Path) -> None:
    result = run_funnel_ab_pipeline(seed=42, output_dir=tmp_path)
    marts = _parse_sql_marts(SQL_MART_PATH)
    assert set(marts.keys()) == {
        "onboarding_funnel_dropoffs",
        "acquisition_channel_breakdown",
        "weekly_cohort_retention",
        "monthly_cohort_retention",
    }

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE funnel_user_events (
            user_id TEXT PRIMARY KEY,
            experiment_group TEXT NOT NULL,
            cohort_week TEXT NOT NULL,
            cohort_month TEXT NOT NULL,
            signup_date TEXT NOT NULL,
            acquisition_channel TEXT NOT NULL,
            platform TEXT NOT NULL,
            installed INTEGER NOT NULL,
            signed_up INTEGER NOT NULL,
            kyc_attempted INTEGER NOT NULL,
            kyc_rejected INTEGER NOT NULL,
            kyc_verified INTEGER NOT NULL,
            activated_first_txn INTEGER NOT NULL,
            retained_w1 INTEGER NOT NULL,
            retained_w2 INTEGER NOT NULL,
            retained_w4 INTEGER NOT NULL,
            early_churn_w1 INTEGER NOT NULL
        );
        """
    )

    with (tmp_path / "user_funnel_events.csv").open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = [
            (
                r["user_id"],
                r["experiment_group"],
                r["cohort_week"],
                r["cohort_month"],
                r["signup_date"],
                r["acquisition_channel"],
                r["platform"],
                int(r["installed"]),
                int(r["signed_up"]),
                int(r["kyc_attempted"]),
                int(r["kyc_rejected"]),
                int(r["kyc_verified"]),
                int(r["activated_first_txn"]),
                int(r["retained_w1"]),
                int(r["retained_w2"]),
                int(r["retained_w4"]),
                int(r["early_churn_w1"]),
            )
            for r in reader
        ]
    conn.executemany(
        "INSERT INTO funnel_user_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
        rows,
    )

    # 1. Funnel drop-offs parity.
    sql_funnel = [dict(r) for r in conn.execute(marts["onboarding_funnel_dropoffs"]).fetchall()]
    py_funnel = [s for s in result.funnel_stages if s.slice_type == "OVERALL"]
    py_funnel_sorted = sorted(py_funnel, key=lambda s: (s.experiment_group, s.stage_order))
    assert len(sql_funnel) == len(py_funnel_sorted) == 8
    for s_row, p_row in zip(sql_funnel, py_funnel_sorted):
        assert s_row["experiment_group"] == p_row.experiment_group
        assert s_row["stage_name"] == p_row.stage_name
        assert s_row["stage_users"] == p_row.stage_users
        assert s_row["cumulative_conversion_rate"] == pytest.approx(p_row.cumulative_conversion_rate, abs=1e-6)
        assert s_row["step_dropoff_rate"] == pytest.approx(p_row.step_dropoff_rate, abs=1e-6)

    # 2. Acquisition channel parity.
    sql_channels = {
        (r["acquisition_channel"], r["experiment_group"]): dict(r)
        for r in conn.execute(marts["acquisition_channel_breakdown"]).fetchall()
    }
    assert {k[0] for k in sql_channels} == set(CHANNELS)
    for r in result.readouts:
        if r.slice_type == "CHANNEL":
            assert sql_channels[(r.slice_name, "Control")]["activated_users"] == r.control_activated
            assert sql_channels[(r.slice_name, "Variant")]["activated_users"] == r.variant_activated

    # 3. Weekly & monthly cohort retention parity.
    sql_weekly = [dict(r) for r in conn.execute(marts["weekly_cohort_retention"]).fetchall()]
    py_weekly = [c for c in result.cohort_retention if c.granularity == "WEEKLY"]
    assert len(sql_weekly) == len(py_weekly) == len(COHORT_WEEKS) * 2
    for s_w, p_w in zip(sql_weekly, py_weekly):
        assert s_w["cohort_week"] == p_w.cohort_id
        assert s_w["experiment_group"] == p_w.experiment_group
        assert s_w["activated_users"] == p_w.activated_users
        assert s_w["w1_retention_rate"] == pytest.approx(p_w.w1_retention_rate, abs=1e-6)
        assert s_w["w4_retention_rate"] == pytest.approx(p_w.w4_retention_rate, abs=1e-6)

    sql_monthly = [dict(r) for r in conn.execute(marts["monthly_cohort_retention"]).fetchall()]
    py_monthly = [c for c in result.cohort_retention if c.granularity == "MONTHLY"]
    assert len(sql_monthly) == len(py_monthly) == 4
    for s_m, p_m in zip(sql_monthly, py_monthly):
        assert s_m["cohort_month"] == p_m.cohort_id
        assert s_m["w4_retention_rate"] == pytest.approx(p_m.w4_retention_rate, abs=1e-6)
    conn.close()


def test_cli_and_exports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["--seed", "42", "--output-dir", str(tmp_path)])
    assert exit_code == 0

    out = capsys.readouterr().out
    assert "ONBOARDING FUNNEL & A/B ACQUISITION READOUT" in out
    assert out.isascii()

    expected_files = (
        "user_funnel_events.csv",
        "funnel_stage_summary.csv",
        "cohort_retention_summary.csv",
        "experiment_readout.csv",
        "experiment_readout.json",
    )
    for fname in expected_files:
        path = tmp_path / fname
        assert path.exists() and path.stat().st_size > 0

    payload = json.loads((tmp_path / "experiment_readout.json").read_text(encoding="utf-8"))
    assert payload["metadata"]["overall_decision"] == "SHIP"
    assert payload["metadata"]["total_users"] == 12000
    assert {r["slice_name"] for r in payload["slice_readouts"]} == set(CHANNELS) | set(PLATFORMS)
