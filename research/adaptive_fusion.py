"""Research extension: item-specific uncertainty and conservative use-first alerts.

No retraining and no test labels are required at inference.  Candidate parameters
must be chosen on training/tuning data; the conformal scale is calibrated on a
separate specimen-disjoint split; the final test set must stay untouched.

Intervals estimate *dataset-defined remaining photographic shelf life*, not
microbiological safety or an approval to eat an item.
"""
from dataclasses import asdict, dataclass
from math import exp, sqrt
from typing import Any


@dataclass(frozen=True)
class FusionParams:
    """Hyperparameters selected on tuning specimens, then held fixed."""
    visual_mae: float
    kb_sigma: float
    kb_multiplier: float = 1.0
    confidence_strength: float = 0.0
    disagreement_strength: float = 0.0
    scale_days: float = 9.0
    conformal_q: float = 1.0

    def to_dict(self):
        return asdict(self)


def adaptive_predict(visual_days: float, rule_days: float, confidence: float,
                     p: FusionParams) -> dict[str, float]:
    """Fuse rule and learned estimates with per-item visual uncertainty.

    When visual confidence falls or the predictors disagree, visual uncertainty
    increases. Whether this is beneficial must be determined experimentally.
    """
    r = max(0.0, float(visual_days))
    k = max(0.0, float(rule_days))
    conf = min(1.0, max(0.0, float(confidence)))
    disagreement = min(4.0, abs(r - k) / max(1.0, p.scale_days))
    s_vis = max(0.25, p.visual_mae) * (
        1.0 + p.confidence_strength * (1.0 - conf)
        + p.disagreement_strength * disagreement
    )
    s_kb = max(0.25, p.kb_sigma * p.kb_multiplier)
    w = s_kb ** 2 / (s_kb ** 2 + s_vis ** 2)
    d_hat = w * r + (1 - w) * k
    # Proxy standard deviation; conformal calibration corrects its scaling.
    scale = max(0.25, sqrt((w * s_vis) ** 2 + ((1 - w) * s_kb) ** 2))
    return {"days": d_hat, "visual_weight": w, "scale": scale,
            "sigma_visual": s_vis, "sigma_kb": s_kb}


def interval(prediction: dict[str, float], q: float) -> tuple[float, float]:
    half = max(0.0, q) * prediction["scale"]
    return max(0.0, prediction["days"] - half), prediction["days"] + half


def use_first_priority(lower_days: float, fresh_score: float,
                       alpha: float = 0.6, beta: float = 0.4, tau: float = 2.0) -> float:
    """Risk-aware ranking using a calibrated lower remaining-life bound."""
    f = max(0.0, min(1.0, float(fresh_score)))
    return alpha * exp(-max(0.0, lower_days) / tau) + beta * (1.0 - f)


def conformity_quantile(scores_by_specimen: dict[str, float], miscoverage: float = 0.1) -> float:
    """Finite-sample split-conformal q across specimen-level *maximum* scores.

    Group maxima target simultaneous coverage of each item's photographed
    sequence, avoiding treating highly correlated daily photos as independent.
    Returns infinity if there are too few calibration groups for the requested
    miscoverage (do not silently invent a finite confidence bound).
    """
    from math import ceil, inf
    if not 0.0 < miscoverage < 1.0:
        raise ValueError("miscoverage must be between zero and one")
    scores = sorted(float(v) for v in scores_by_specimen.values())
    n = len(scores)
    if n == 0:
        raise ValueError("No calibration specimens supplied")
    k = ceil((n + 1) * (1.0 - miscoverage))
    return scores[k - 1] if k <= n else inf


def alert_use_first(lower_days: float, threshold_days: float = 1.0) -> bool:
    """Urgency alert, NOT a food-safety assessment."""
    return lower_days <= threshold_days
