"""Probability gates and stable candidate sampling."""

import math

from .seed import draw


def enabled(seed, field, counter, category_weight, field_weight):
    probability = category_weight * field_weight
    return probability > 0 and draw(seed, field, counter, "enabled") < probability


def weighted_choice(candidates, seed, field, counter, overrides):
    pool = sorted((item for item in candidates if item["enabled"] and item.get("weight", 1) > 0
                   and overrides.get(item["id"], 1) > 0), key=lambda item: item["id"])
    if not pool:
        return None
    # Log-space normalization handles even opposing extreme finite factors.
    logs = [math.log(item.get("weight", 1)) + math.log(overrides.get(item["id"], 1)) for item in pool]
    scale = max(logs)
    weights = [math.exp(value - scale) for value in logs]
    threshold = draw(seed, field, counter) * sum(weights)
    cumulative = 0.0
    for item, weight in zip(pool, weights):
        cumulative += weight
        if threshold < cumulative:
            return item
    return pool[-1]
