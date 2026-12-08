from app.services.lottery import make_derangement_pairs
import pytest


def test_pairs_are_derangement():
    for n in (2, 3, 5, 10, 50):
        ids = list(range(1, n + 1))
        pairs = make_derangement_pairs(ids)
        assert len(pairs) == n
        givers = [g for g, _ in pairs]
        recipients = [r for _, r in pairs]
        assert sorted(givers) == ids
        assert sorted(recipients) == ids
        for g, r in pairs:
            assert g != r


def test_rejects_too_few():
    with pytest.raises(ValueError):
        make_derangement_pairs([1])


def test_rejects_duplicates():
    with pytest.raises(ValueError):
        make_derangement_pairs([1, 1, 2])
