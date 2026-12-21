"""Deterministic statistical and mathematical evaluators for agent eval gates.

Implements zero-dependency, sub-millisecond evaluation science formulas:
retrieval ranking (MAP@k, nDCG@k, token F1), trajectory edit similarity,
multi-turn reliability (unbiased pass@k, pass^k), probability calibration
(ECE, Brier, AUGRC, penalized guessing), inter-rater agreement (Cohen's Kappa,
Gwet's AC1, MCC, Youden's J), and statistical ship gates (Rogan-Gladen,
Exact McNemar, Paired Bootstrap CI, PPI++ CI, and MDE).
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence


def percentile(values: Sequence[float], pct: float) -> float:
    """Compute linear-interpolated percentile for a numeric sequence.

    Args:
        values: Non-empty numeric observations.
        pct: Percentile in ``[0.0, 100.0]``.

    Returns:
        Interpolated percentile value.
    """
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(float(ordered[0]), 4)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(float(ordered[lo]), 4)
    frac = rank - lo
    val = ordered[lo] * (1.0 - frac) + ordered[hi] * frac
    return round(float(val), 4)


def token_f1(prediction: str, reference_terms: Sequence[str]) -> float:
    """Compute token-level F1 overlap between text and reference keywords.

    Args:
        prediction: Candidate text output.
        reference_terms: Expected domain terms or identifiers.

    Returns:
        F1 score in ``[0.0, 1.0]``.
    """
    pred_low = prediction.lower()
    ref_set = {t.lower().strip() for t in reference_terms if t.strip()}
    if not ref_set:
        return 1.0
    hits = sum(1 for term in ref_set if term in pred_low)
    recall = hits / len(ref_set)
    pred_tokens = {tok for tok in pred_low.replace(",", " ").split() if tok}
    precision = hits / max(min(len(pred_tokens), len(ref_set)), 1)
    if (precision + recall) <= 0.0:
        return 0.0
    return round((2.0 * precision * recall) / (precision + recall), 4)


def mean_average_precision(
    ranked_items: Sequence[str],
    relevant_items: set[str],
    k: int = 5,
) -> float:
    """Compute Average Precision at k for a single ranked retrieval list.

    Args:
        ranked_items: Ordered retrieved identifiers.
        relevant_items: Ground-truth relevant identifiers.
        k: Cutoff rank.

    Returns:
        Average precision in ``[0.0, 1.0]``.
    """
    if not relevant_items or k <= 0:
        return 0.0
    hits = 0
    precision_sum = 0.0
    seen: set[str] = set()
    for idx, item in enumerate(ranked_items[:k], start=1):
        if item in relevant_items and item not in seen:
            seen.add(item)
            hits += 1
            precision_sum += hits / idx
    denom = min(len(relevant_items), k)
    return round(precision_sum / max(denom, 1), 4)


def ndcg_at_k(
    ranked_items: Sequence[str],
    relevant_items: set[str],
    k: int = 5,
) -> float:
    """Compute binary Normalized Discounted Cumulative Gain at k.

    Args:
        ranked_items: Ordered retrieved identifiers.
        relevant_items: Ground-truth relevant identifiers.
        k: Cutoff rank.

    Returns:
        nDCG@k score in ``[0.0, 1.0]``.
    """
    if not relevant_items or k <= 0:
        return 0.0
    dcg = 0.0
    seen: set[str] = set()
    for idx, item in enumerate(ranked_items[:k], start=1):
        if item in relevant_items and item not in seen:
            seen.add(item)
            dcg += 1.0 / math.log2(idx + 1)
    ideal_hits = min(len(relevant_items), k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    return round(min(dcg / idcg, 1.0), 4) if idcg > 0.0 else 0.0


def normalized_levenshtein(
    seq_a: Sequence[str],
    seq_b: Sequence[str],
) -> float:
    """Compute normalized Levenshtein similarity between two tool trajectories.

    Args:
        seq_a: Observed sequence of tool/agent steps.
        seq_b: Expected reference sequence.

    Returns:
        Similarity score in ``[0.0, 1.0]`` where 1.0 is an exact match.
    """
    m, n = len(seq_a), len(seq_b)
    if m == 0 and n == 0:
        return 1.0
    if m == 0 or n == 0:
        return 0.0
    prev = list(range(n + 1))
    for i in range(1, m + 1):
        curr = [i] + [0] * n
        for j in range(1, n + 1):
            cost = 0 if seq_a[i - 1] == seq_b[j - 1] else 1
            curr[j] = min(
                prev[j] + 1,
                curr[j - 1] + 1,
                prev[j - 1] + cost,
            )
        prev = curr
    dist = prev[n]
    return round(1.0 - (dist / max(m, n)), 4)


def unbiased_pass_at_k(n: int, c: int, k: int) -> float:
    """Compute the unbiased Chen et al. pass@k estimator.

    Args:
        n: Total sampled trials.
        c: Number of successful trials.
        k: Target k draws.

    Returns:
        Unbiased pass@k probability in ``[0.0, 1.0]``.
    """
    if n <= 0 or k <= 0:
        return 0.0
    k_eff = min(k, n)
    if n - c < k_eff:
        return 1.0
    fail_ratio = math.comb(n - c, k_eff) / math.comb(n, k_eff)
    return round(1.0 - fail_ratio, 4)


def combinatorial_pass_pow_k(n: int, c: int, k: int) -> float:
    """Compute combinatorial pass^k reliability (all k trials succeed).

    Args:
        n: Total sampled trials.
        c: Number of successful trials.
        k: Consecutive successes required.

    Returns:
        pass^k probability in ``[0.0, 1.0]``.
    """
    if n <= 0 or k <= 0 or c < 0:
        return 0.0
    if k <= n and c >= k:
        return round(math.comb(c, k) / math.comb(n, k), 4)
    p = min(max(c / n, 0.0), 1.0)
    return round(p**k, 4)


def expected_calibration_error(
    confidences: Sequence[float],
    outcomes: Sequence[int],
    num_bins: int = 5,
) -> float:
    """Compute Expected Calibration Error (ECE) over equal-width bins.

    Args:
        confidences: Predicted success probabilities in ``[0.0, 1.0]``.
        outcomes: Binary ground-truth labels (0 or 1).
        num_bins: Number of calibration bins.

    Returns:
        ECE value in ``[0.0, 1.0]`` (lower is better calibrated).
    """
    total = len(confidences)
    if total == 0 or total != len(outcomes):
        return 0.0
    ece = 0.0
    for b in range(num_bins):
        lo = b / num_bins
        hi = (b + 1) / num_bins
        idxs = [
            i
            for i, p in enumerate(confidences)
            if (lo <= p <= hi if b == num_bins - 1 else lo <= p < hi)
        ]
        if not idxs:
            continue
        avg_conf = sum(confidences[i] for i in idxs) / len(idxs)
        avg_acc = sum(outcomes[i] for i in idxs) / len(idxs)
        ece += (len(idxs) / total) * abs(avg_acc - avg_conf)
    return round(ece, 4)


def brier_score(
    confidences: Sequence[float],
    outcomes: Sequence[int],
) -> float:
    """Compute Brier score (mean squared probability error).

    Args:
        confidences: Predicted probabilities in ``[0.0, 1.0]``.
        outcomes: Binary ground-truth labels (0 or 1).

    Returns:
        Brier score in ``[0.0, 1.0]`` (lower is better).
    """
    if not confidences or len(confidences) != len(outcomes):
        return 0.0
    sq_err = sum(
        (p - float(y)) ** 2 for p, y in zip(confidences, outcomes, strict=True)
    )
    return round(sq_err / len(confidences), 4)


def augrc_risk_coverage(
    confidences: Sequence[float],
    outcomes: Sequence[int],
) -> float:
    """Compute Area Under Generalized Risk-Coverage curve (AUGRC).

    Lower is better: 0.0 indicates zero selective errors across all coverage
    thresholds.

    Args:
        confidences: Predicted confidence scores.
        outcomes: Binary correctness labels (1 = correct, 0 = error).

    Returns:
        AUGRC in ``[0.0, 1.0]``.
    """
    n = len(confidences)
    if n == 0 or n != len(outcomes):
        return 0.0
    ranked = sorted(
        zip(confidences, outcomes, strict=True),
        key=lambda item: item[0],
        reverse=True,
    )
    cum_errors = 0
    area = 0.0
    for _, y in ranked:
        if y == 0:
            cum_errors += 1
        generalized_risk = cum_errors / n
        area += generalized_risk * (1.0 / n)
    return round(area, 4)


def penalized_guessing_score(
    answered: Sequence[bool],
    correct: Sequence[bool],
    penalty: float = 1.0,
) -> float:
    """Compute penalized accuracy discouraging confident wrong guesses.

    Args:
        answered: Whether the model emitted a verified claim (vs abstained).
        correct: Whether the claim matched ground truth.
        penalty: Deduction applied to wrong non-abstained predictions.

    Returns:
        Mean penalized score in ``[-penalty, 1.0]``.
    """
    n = len(answered)
    if n == 0 or n != len(correct):
        return 0.0
    total = 0.0
    for ans, ok in zip(answered, correct, strict=True):
        if not ans:
            continue
        total += 1.0 if ok else -penalty
    return round(total / n, 4)


def binary_confusion_stats(
    y_true: Sequence[int],
    y_pred: Sequence[int],
) -> dict[str, float]:
    """Compute binary judge calibration and inter-rater agreement statistics.

    Includes precision, recall, macro F1, TPR, TNR, Youden's J, Cohen's Kappa,
    Gwet's AC1 (kappa-paradox resistant), Matthews Correlation Coefficient,
    and Rogan-Gladen bias-corrected true prevalence.

    Args:
        y_true: Ground-truth binary labels (0 or 1).
        y_pred: Predicted/judge binary labels (0 or 1).

    Returns:
        Dictionary of normalized evaluation science metrics.
    """
    n = len(y_true)
    if n == 0 or n != len(y_pred):
        return {
            "precision": 0.0,
            "recall": 0.0,
            "macro_f1": 0.0,
            "judge_tpr": 0.0,
            "judge_tnr": 0.0,
            "youdens_j": 0.0,
            "cohens_kappa": 0.0,
            "gwets_ac1": 0.0,
            "mcc": 0.0,
            "rogan_gladen_true_rate": 0.0,
        }

    pairs = list(zip(y_true, y_pred, strict=True))
    tp = sum(1 for t, p in pairs if t == 1 and p == 1)
    tn = sum(1 for t, p in pairs if t == 0 and p == 0)
    fp = sum(1 for t, p in pairs if t == 0 and p == 1)
    fn = sum(1 for t, p in pairs if t == 1 and p == 0)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1_pos = (
        (2.0 * precision * recall) / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    prec_neg = tn / (tn + fn) if (tn + fn) > 0 else 1.0
    rec_neg = tn / (tn + fp) if (tn + fp) > 0 else 1.0
    f1_neg = (
        (2.0 * prec_neg * rec_neg) / (prec_neg + rec_neg)
        if (prec_neg + rec_neg) > 0
        else 0.0
    )
    macro_f1 = (f1_pos + f1_neg) / 2.0

    tpr = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    tnr = tn / (tn + fp) if (tn + fp) > 0 else 1.0
    youdens_j = tpr + tnr - 1.0

    po = (tp + tn) / n
    p_true_pos = (tp + fn) / n
    p_pred_pos = (tp + fp) / n
    pe_kappa = (p_true_pos * p_pred_pos) + (
        (1.0 - p_true_pos) * (1.0 - p_pred_pos)
    )
    cohens_kappa = (
        (po - pe_kappa) / (1.0 - pe_kappa)
        if abs(1.0 - pe_kappa) > 1e-9
        else (1.0 if po == 1.0 else 0.0)
    )

    pi_1 = (p_true_pos + p_pred_pos) / 2.0
    pe_gwet = 2.0 * pi_1 * (1.0 - pi_1)
    gwets_ac1 = (
        (po - pe_gwet) / (1.0 - pe_gwet)
        if abs(1.0 - pe_gwet) > 1e-9
        else (1.0 if po == 1.0 else 0.0)
    )

    mcc_denom = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    mcc = (
        ((tp * tn) - (fp * fn)) / mcc_denom
        if mcc_denom > 0.0
        else (1.0 if po == 1.0 else 0.0)
    )

    apparent_prev = (tp + fp) / n
    denom_rg = tpr + tnr - 1.0
    if abs(denom_rg) > 1e-9:
        rg_raw = (apparent_prev + tnr - 1.0) / denom_rg
        rogan_gladen = min(max(rg_raw, 0.0), 1.0)
    else:
        rogan_gladen = apparent_prev

    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "macro_f1": round(macro_f1, 4),
        "judge_tpr": round(tpr, 4),
        "judge_tnr": round(tnr, 4),
        "youdens_j": round(youdens_j, 4),
        "cohens_kappa": round(cohens_kappa, 4),
        "gwets_ac1": round(gwets_ac1, 4),
        "mcc": round(mcc, 4),
        "rogan_gladen_true_rate": round(rogan_gladen, 4),
    }


def exact_mcnemar_p_value(
    baseline_pass: Sequence[int],
    candidate_pass: Sequence[int],
) -> float:
    """Compute two-sided exact binomial McNemar p-value for paired PR gates.

    Args:
        baseline_pass: Binary pass indicators (0/1) for baseline system.
        candidate_pass: Binary pass indicators (0/1) for candidate system.

    Returns:
        Two-sided exact p-value in ``[0.0, 1.0]``.
    """
    if len(baseline_pass) != len(candidate_pass):
        return 1.0
    b = sum(
        1
        for x, y in zip(baseline_pass, candidate_pass, strict=True)
        if x == 1 and y == 0
    )
    c = sum(
        1
        for x, y in zip(baseline_pass, candidate_pass, strict=True)
        if x == 0 and y == 1
    )
    n_disc = b + c
    if n_disc == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n_disc, i) for i in range(k + 1)) * (0.5**n_disc)
    return round(min(2.0 * tail, 1.0), 4)


def paired_bootstrap_ci(
    scores: Sequence[float],
    resamples: int = 500,
    seed: int = 42,
) -> tuple[float, float]:
    """Compute deterministic 95% bootstrap confidence interval for mean score.

    Args:
        scores: Observed per-case scalar scores.
        resamples: Number of bootstrap draws.
        seed: Deterministic RNG seed for reproducible CI gates.

    Returns:
        Tuple of ``(lower_95, upper_95)``.
    """
    n = len(scores)
    if n == 0:
        return (0.0, 0.0)
    rng = random.Random(seed)
    means: list[float] = []
    for _ in range(resamples):
        sample_sum = sum(scores[rng.randrange(n)] for _ in range(n))
        means.append(sample_sum / n)
    means.sort()
    lo_idx = max(0, int(0.025 * resamples))
    hi_idx = min(resamples - 1, int(0.975 * resamples))
    return (round(means[lo_idx], 4), round(means[hi_idx], 4))


def ppi_confidence_interval(
    y_labeled: Sequence[float],
    f_labeled: Sequence[float],
    f_unlabeled: Sequence[float],
) -> tuple[float, float]:
    """Compute Prediction-Powered Inference (PPI++) 95% confidence interval.

    Combines automated judge predictions on unlabeled samples with ground-truth
    rectifier residuals on labeled golden samples.

    Args:
        y_labeled: Ground-truth scores on labeled cases.
        f_labeled: Judge predictions on labeled cases.
        f_unlabeled: Judge predictions on unlabeled cases.

    Returns:
        Tuple of ``(ppi_ci_low, ppi_ci_high)`` clipped to ``[0.0, 1.0]``.
    """
    n = len(y_labeled)
    m = len(f_unlabeled)
    if n == 0 or n != len(f_labeled):
        return (0.0, 0.0)
    residuals = [
        float(y) - float(f) for y, f in zip(y_labeled, f_labeled, strict=True)
    ]
    mean_res = sum(residuals) / n
    mean_unlabeled = sum(f_unlabeled) / m if m > 0 else sum(f_labeled) / n
    theta_hat = mean_unlabeled + mean_res

    var_res = (
        sum((r - mean_res) ** 2 for r in residuals) / max(n - 1, 1)
        if n > 1
        else 0.0
    )
    var_f = (
        sum((f - mean_unlabeled) ** 2 for f in f_unlabeled) / max(m - 1, 1)
        if m > 1
        else 0.0
    )
    se = math.sqrt((var_res / n) + (var_f / max(m, 1)))
    lo = min(max(theta_hat - 1.96 * se, 0.0), 1.0)
    hi = min(max(theta_hat + 1.96 * se, 0.0), 1.0)
    return (round(lo, 4), round(hi, 4))


def minimum_detectable_effect(
    sample_size: int,
    baseline_rate: float = 0.90,
) -> float:
    """Compute two-sided Minimum Detectable Effect at alpha=0.05, power=0.80.

    Args:
        sample_size: Number of evaluated benchmark cases N.
        baseline_rate: Baseline pass proportion in ``(0, 1)``.

    Returns:
        Minimum detectable effect size in ``[0.0, 1.0]``.
    """
    if sample_size <= 0:
        return 1.0
    p = min(max(baseline_rate, 0.05), 0.95)
    z_sum = 1.96 + 0.8416
    mde = z_sum * math.sqrt((2.0 * p * (1.0 - p)) / sample_size)
    return round(min(mde, 1.0), 4)
