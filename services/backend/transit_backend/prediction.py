from dataclasses import dataclass
from math import sqrt


@dataclass(frozen=True)
class ReliabilityPosterior:
    probability_operated: float
    probability_not_operated: float
    evidence_count: int
    uncertainty: float
    status: str


def beta_binomial_reliability(
    operated: int,
    not_operated: int,
    *,
    prior_operated: float = 98.0,
    prior_not_operated: float = 2.0,
    minimum_evidence: int = 8,
) -> ReliabilityPosterior:
    """Return a conservative, smoothed operation probability.

    The prior prevents a single miss last week from becoming a cancellation warning.
    Unknown or conflicting outcomes must never be passed into this function.
    """

    if operated < 0 or not_operated < 0:
        raise ValueError("Outcome counts cannot be negative")
    alpha = prior_operated + operated
    beta = prior_not_operated + not_operated
    total = alpha + beta
    mean = alpha / total
    variance = (alpha * beta) / ((total**2) * (total + 1))
    evidence_count = operated + not_operated
    return ReliabilityPosterior(
        probability_operated=mean,
        probability_not_operated=1 - mean,
        evidence_count=evidence_count,
        uncertainty=1.96 * sqrt(variance),
        status="learning" if evidence_count < minimum_evidence else "eligible",
    )


def warning_allowed(
    posterior: ReliabilityPosterior,
    *,
    feed_healthy: bool,
    corroborating_current_evidence: bool,
    threshold: float = 0.80,
) -> bool:
    return (
        posterior.status == "eligible"
        and posterior.probability_not_operated >= threshold
        and feed_healthy
        and corroborating_current_evidence
    )

