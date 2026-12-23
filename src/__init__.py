"""Onboarding Funnel & A/B Acquisition Analytics package."""

from .ab_funnel_analysis import (
    AS_OF_DATE,
    CHANNELS,
    COHORT_WEEKS,
    DEFAULT_SEED,
    FUNNEL_STAGES,
    PLATFORMS,
    DecisionGateThresholds,
    run_funnel_ab_pipeline,
)

__all__ = [
    "AS_OF_DATE",
    "CHANNELS",
    "COHORT_WEEKS",
    "DEFAULT_SEED",
    "FUNNEL_STAGES",
    "PLATFORMS",
    "DecisionGateThresholds",
    "run_funnel_ab_pipeline",
]
