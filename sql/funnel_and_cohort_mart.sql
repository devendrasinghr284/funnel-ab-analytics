-- =============================================================================
-- Onboarding Funnel & Cohort Retention Mart (Portable ANSI SQL)
-- Author: Devendra Singh Rajawat (devendrasinghr284)
-- Practice: Pinkraj Dev Consultancy Services Pvt. Ltd.
--
-- Expected Relational Input Table:
--   funnel_user_events (
--     user_id, experiment_group, cohort_week, cohort_month, signup_date,
--     acquisition_channel, platform, installed, signed_up, kyc_attempted,
--     kyc_rejected, kyc_verified, activated_first_txn,
--     retained_w1, retained_w2, retained_w4, early_churn_w1
--   )
--
-- Compatibility: Portable ANSI SQL CTEs + standard window functions
-- (SQLite 3.25+, PostgreSQL, Snowflake, DuckDB, BigQuery).
-- =============================================================================

-- MART_QUERY: onboarding_funnel_dropoffs
WITH stage_counts AS (
    SELECT experiment_group, 1 AS stage_order, 'Install' AS stage_name, SUM(installed) AS stage_users
    FROM funnel_user_events
    GROUP BY experiment_group
    UNION ALL
    SELECT experiment_group, 2 AS stage_order, 'Signup' AS stage_name, SUM(signed_up) AS stage_users
    FROM funnel_user_events
    GROUP BY experiment_group
    UNION ALL
    SELECT experiment_group, 3 AS stage_order, 'KYC_Verified' AS stage_name, SUM(kyc_verified) AS stage_users
    FROM funnel_user_events
    GROUP BY experiment_group
    UNION ALL
    SELECT experiment_group, 4 AS stage_order, 'Activated_First_Txn' AS stage_name, SUM(activated_first_txn) AS stage_users
    FROM funnel_user_events
    GROUP BY experiment_group
),
with_benchmarks AS (
    SELECT
        experiment_group,
        stage_order,
        stage_name,
        stage_users,
        FIRST_VALUE(stage_users) OVER (PARTITION BY experiment_group ORDER BY stage_order) AS install_base_users,
        COALESCE(
            LAG(stage_users) OVER (PARTITION BY experiment_group ORDER BY stage_order),
            stage_users
        ) AS prev_stage_users
    FROM stage_counts
)
SELECT
    experiment_group,
    stage_order,
    stage_name,
    stage_users,
    install_base_users,
    ROUND(CAST(stage_users AS REAL) / install_base_users, 6) AS cumulative_conversion_rate,
    ROUND(CAST(stage_users AS REAL) / prev_stage_users, 6) AS step_conversion_rate,
    ROUND(
        CASE
            WHEN stage_order = 1 THEN 0.0
            ELSE 1.0 - (CAST(stage_users AS REAL) / prev_stage_users)
        END,
        6
    ) AS step_dropoff_rate
FROM with_benchmarks
ORDER BY experiment_group, stage_order;

-- MART_QUERY: acquisition_channel_breakdown
SELECT
    acquisition_channel,
    experiment_group,
    SUM(installed) AS installed_users,
    SUM(signed_up) AS signed_up_users,
    SUM(kyc_attempted) AS kyc_attempted_users,
    SUM(kyc_rejected) AS kyc_rejected_users,
    SUM(kyc_verified) AS kyc_verified_users,
    SUM(activated_first_txn) AS activated_users,
    ROUND(CAST(SUM(activated_first_txn) AS REAL) / SUM(installed), 6) AS activation_rate,
    ROUND(
        CASE
            WHEN SUM(kyc_attempted) > 0 THEN CAST(SUM(kyc_rejected) AS REAL) / SUM(kyc_attempted)
            ELSE 0.0
        END,
        6
    ) AS kyc_rejection_rate,
    ROUND(
        CASE
            WHEN SUM(activated_first_txn) > 0 THEN CAST(SUM(early_churn_w1) AS REAL) / SUM(activated_first_txn)
            ELSE 0.0
        END,
        6
    ) AS early_churn_rate
FROM funnel_user_events
GROUP BY acquisition_channel, experiment_group
ORDER BY acquisition_channel, experiment_group;

-- MART_QUERY: weekly_cohort_retention
SELECT
    cohort_week,
    experiment_group,
    SUM(installed) AS installed_users,
    SUM(activated_first_txn) AS activated_users,
    ROUND(CAST(SUM(activated_first_txn) AS REAL) / SUM(installed), 6) AS activation_rate,
    SUM(retained_w1) AS retained_w1_users,
    SUM(retained_w2) AS retained_w2_users,
    SUM(retained_w4) AS retained_w4_users,
    ROUND(
        CASE
            WHEN SUM(activated_first_txn) > 0 THEN CAST(SUM(retained_w1) AS REAL) / SUM(activated_first_txn)
            ELSE 0.0
        END,
        6
    ) AS w1_retention_rate,
    ROUND(
        CASE
            WHEN SUM(activated_first_txn) > 0 THEN CAST(SUM(retained_w2) AS REAL) / SUM(activated_first_txn)
            ELSE 0.0
        END,
        6
    ) AS w2_retention_rate,
    ROUND(
        CASE
            WHEN SUM(activated_first_txn) > 0 THEN CAST(SUM(retained_w4) AS REAL) / SUM(activated_first_txn)
            ELSE 0.0
        END,
        6
    ) AS w4_retention_rate
FROM funnel_user_events
GROUP BY cohort_week, experiment_group
ORDER BY cohort_week, experiment_group;

-- MART_QUERY: monthly_cohort_retention
SELECT
    cohort_month,
    experiment_group,
    SUM(installed) AS installed_users,
    SUM(activated_first_txn) AS activated_users,
    ROUND(CAST(SUM(activated_first_txn) AS REAL) / SUM(installed), 6) AS activation_rate,
    SUM(retained_w1) AS retained_w1_users,
    SUM(retained_w2) AS retained_w2_users,
    SUM(retained_w4) AS retained_w4_users,
    ROUND(
        CASE
            WHEN SUM(activated_first_txn) > 0 THEN CAST(SUM(retained_w1) AS REAL) / SUM(activated_first_txn)
            ELSE 0.0
        END,
        6
    ) AS w1_retention_rate,
    ROUND(
        CASE
            WHEN SUM(activated_first_txn) > 0 THEN CAST(SUM(retained_w2) AS REAL) / SUM(activated_first_txn)
            ELSE 0.0
        END,
        6
    ) AS w2_retention_rate,
    ROUND(
        CASE
            WHEN SUM(activated_first_txn) > 0 THEN CAST(SUM(retained_w4) AS REAL) / SUM(activated_first_txn)
            ELSE 0.0
        END,
        6
    ) AS w4_retention_rate
FROM funnel_user_events
GROUP BY cohort_month, experiment_group
ORDER BY cohort_month, experiment_group;
