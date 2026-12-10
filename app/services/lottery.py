from __future__ import annotations

import random


def make_derangement_pairs(user_ids: list[int]) -> list[tuple[int, int]]:
    """Случайный деранж: каждый дарит следующему в перемешанном цикле.

    Никто не дарит себе при len >= 2; каждый выступает ровно один раз
    как даритель и один раз как получатель.
    """
    if len(user_ids) < 2:
        raise ValueError("need at least 2 participants")

    ids = list(user_ids)
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate user ids")

    random.SystemRandom().shuffle(ids)
    n = len(ids)
    return [(ids[i], ids[(i + 1) % n]) for i in range(n)]
