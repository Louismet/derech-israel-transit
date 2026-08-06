from transit_backend.prediction import beta_binomial_reliability, warning_allowed


def test_one_previous_miss_is_only_a_weak_signal() -> None:
    posterior = beta_binomial_reliability(operated=0, not_operated=1)
    assert posterior.probability_not_operated < 0.05
    assert posterior.status == "learning"


def test_warning_requires_current_corroboration() -> None:
    posterior = beta_binomial_reliability(
        operated=1, not_operated=40, prior_operated=1, prior_not_operated=1
    )
    assert warning_allowed(
        posterior, feed_healthy=True, corroborating_current_evidence=False
    ) is False
    assert warning_allowed(
        posterior, feed_healthy=True, corroborating_current_evidence=True
    ) is True


def test_unknown_outcomes_cannot_be_encoded_as_negative_counts() -> None:
    try:
        beta_binomial_reliability(-1, 0)
    except ValueError:
        pass
    else:
        raise AssertionError("negative counts must be rejected")

