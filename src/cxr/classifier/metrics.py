"""How well scores separate pictures with a finding from pictures without."""

import numpy as np


def auc(sick: np.ndarray, healthy: np.ndarray) -> float:
    """Chance that a picture with the finding scores higher than one without. Ties count half."""
    order = np.sort(healthy)
    below = np.searchsorted(order, sick, "left") + np.searchsorted(order, sick, "right")
    return float(below.mean() / 2 / len(healthy))
