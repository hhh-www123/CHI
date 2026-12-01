"""Constraint-first Pareto fronts + weighted TOPSIS reranker for CHI.

Designed to be called only AFTER candidate_api.review_candidates() has run
patch_guard.validate_patch(). It NEVER grants patch permissions or writes state.
No model self-reported scores are used.
"""
from __future__ import annotations

from math import sqrt
from typing import Any

from .fidelity_metrics import evaluate_fidelity

# High-dimensional data are optional: an objective contributes only when a
# trusted measurement exists for every candidate in the same request.
DEFAULT_WEIGHTS = {
    'goalCompletion': 0.22,
    'functionalFit': 0.15,
    'scopeF1': 0.15,
    'stateStability': 0.15,
    'layoutFit': 0.07,
    'componentIdentityFit': 0.07,
    'changeEconomy': 0.08,
    'editMagnitudeEconomy': 0.06,
    'structuralFit': 0.05,
}
METHOD = 'constraint-first-pareto-topsis-v2-shadow'


def _usable(value: Any) -> bool:
    from math import isfinite
    return isinstance(value, (float, int)) and not isinstance(value, bool) and isfinite(value) and 0 <= value <= 1


def _dominates(left: dict, right: dict, keys: list[str]) -> bool:
    return (all(left[k] >= right[k] for k in keys)
            and any(left[k] > right[k] for k in keys))


def _fronts(records: list[dict], keys: list[str]) -> list[list[int]]:
    remaining = set(range(len(records)))
    fronts = []
    while remaining:
        layer = sorted(i for i in remaining
                       if not any(_dominates(records[j], records[i], keys)
                                  for j in remaining if i != j))
        if not layer:  # Defensive against bad values or broken comparison
            raise RuntimeError('Non-dominated sorting failed')
        fronts.append(layer)
        remaining.difference_update(layer)
    return fronts


def _topsis(records: list[dict], keys: list[str], weights: dict) -> list[float]:
    """Weighted min-max normalization within the given Pareto front."""
    if not records:
        return []
    varying = [k for k in keys if max(row[k] for row in records) > min(row[k] for row in records)]
    if not varying:
        return [0.5] * len(records)
    mass = sum(weights[k] for k in varying)
    normalized = []
    for row in records:
        normalized.append([(row[k] - min(r[k] for r in records)) /
                           (max(r[k] for r in records) - min(r[k] for r in records))
                           * weights[k] / mass for k in varying])
    high = [weights[k]/mass for k in varying]
    result = []
    for vector in normalized:
        d_best = sqrt(sum((a-b)**2 for a,b in zip(vector,high)))
        d_worst = sqrt(sum(v*v for v in vector))
        result.append(d_worst/(d_worst+d_best) if d_worst+d_best else 0.5)
    return result


def optimize_candidates(candidates: list[dict], weights: dict | None = None) -> dict:
    """Rank candidates shaped like {id, metrics, eligible?}.

    Non-eligible items are omitted. Hard checks must be performed upstream.
    Each candidate gets rank/front/score. Missing dimensions are not imputed.
    """
    if not isinstance(candidates, list):
        raise ValueError('candidates must be a list')
    if not candidates:
        return {'method': METHOD, 'ranked': [], 'objectiveKeys': [], 'excludedObjectives': list(DEFAULT_WEIGHTS)}
    chosen = weights if weights is not None else DEFAULT_WEIGHTS
    if not isinstance(chosen, dict) or not chosen or any(not _usable(v) or v <= 0 for v in chosen.values()):
        raise ValueError('weights must be positive finite numbers <= 1')
    if any(not isinstance(entry, dict) or not isinstance(entry.get('metrics'), dict) for entry in candidates):
        raise ValueError('Every candidate needs a metrics object')
    ids = [entry.get('id') for entry in candidates]
    if len(set(ids)) != len(ids) or any(not isinstance(i, str) or not i for i in ids):
        raise ValueError('Candidate IDs must be unique nonempty strings')
    # A known hard/goal/function failure cannot trade against edit economy.
    # This numerical helper does not establish eligibility for unknown records.
    eligible = [entry for entry in candidates if entry.get('eligible', True) is True
                and all(entry.get('metrics', {}).get(k) is None or entry['metrics'][k] == 1
                        for k in ('structuralFit', 'goalCompletion', 'functionalFit'))]
    rejected = [{'id': e['id'], 'reason': 'upstream_ineligible' if e.get('eligible', True) is not True else 'known_hard_goal_or_function_failure'}
                for e in candidates if e not in eligible]
    if not eligible:
        return {'method': METHOD, 'ranked': [], 'objectiveKeys': [], 'excludedObjectives': list(chosen), 'rejected': rejected}
    for item in eligible:
        if not isinstance(item.get('metrics'), dict):
            raise ValueError('Every candidate needs metrics')
    keys = [k for k in chosen if all(_usable(item['metrics'].get(k)) for item in eligible)]
    # Fixed dimensions do not distinguish candidates; remove from ranking.
    varying = [k for k in keys if len({item['metrics'][k] for item in eligible}) > 1]
    fronts = _fronts([entry['metrics'] for entry in eligible], varying)
    rankings = []
    n_front = len(fronts)
    for front_index, group in enumerate(fronts):
        closeness = _topsis([eligible[i]['metrics'] for i in group], varying, chosen)
        for item_index, closeness_value in zip(group, closeness):
            item = eligible[item_index]
            # Guarantee a strict front priority: one frontier dominates another
            # regardless of the TOPSIS score within its own frontier.
            score = (n_front-front_index-1 + (0.10+0.80*closeness_value))/n_front
            rankings.append({
                'id': item.get('id', str(item_index)),
                'strategy': item.get('strategy'),
                'front': front_index+1,
                'topsis': round(closeness_value, 6),
                'score': round(score, 6),
                'metrics': item['metrics'],
            })
    rankings.sort(key=lambda row: (-row['score'], str(row['id'])))
    for index, item in enumerate(rankings, 1):
        item['rank'] = index
    return {
        'method': METHOD,
        'ranked': rankings,
        'objectiveKeys': varying,
        'excludedObjectives': [k for k in chosen if k not in varying],
        'excludedReasons': {k: 'constant' if k in keys else 'missing_or_invalid_measurement' for k in chosen if k not in varying},
        'rejected': rejected,
        'independentGoalsAvailable': all(_usable(e['metrics'].get('goalCompletion')) for e in eligible),
        'weights': {k: chosen[k]/sum(chosen[v] for v in varying) for k in varying} if varying else {},
        'note': '仅按所有候选均有可信数值且能区分候选的指标排序；缺失维度不插值。',
    }


def rerank_results(results: list[dict], accepted: list[dict], instruction: str = '') -> dict:
    """Compatible with backend.candidate_api results/accepted shapes.

    Shadow only: preserves evaluation.score/method/metrics and input order.
    No production integration is enabled. Hard eligibility is required here.
    """
    checked_by_strategy = {item['strategy']: item['checked'] for item in accepted}
    inputs = []
    for candidate in results:
        checked = checked_by_strategy[candidate['strategy']]
        evidence = evaluate_fidelity(checked)
        inputs.append({'id': candidate['candidateId'], 'strategy': candidate['strategy'],
                       'metrics': evidence['metrics'],
                       'eligible': evidence['metrics']['structuralFit'] == 1 and
                                   not evidence['paths']['unauthorized']})
    report = optimize_candidates(inputs)
    ranked = {item['id']: item for item in report['ranked']}
    for candidate, inp in zip(results, inputs):
        old = candidate.setdefault('evaluation', {})
        rank = ranked.get(inp['id'])
        old['legacyScore'] = old.get('score')
        old['advanced'] = {
            'shadowOnly': True, 'method': report['method'],
            'rank': rank['rank'] if rank else None, 'paretoFront': rank['front'] if rank else None,
            'shadowScore': rank['score'] if rank else None,
            'topsisCloseness': rank['topsis'] if rank else None,
            'measuredMetrics': inp['metrics'],
            'usedObjectives': report['objectiveKeys'],
            'excludedObjectives': report['excludedObjectives'],
            'warning': 'legacy evaluation.metrics are heuristic proxies, not true semantic/functional/user-study scores',
        }
        old.setdefault('evidence', []).append(
            '高级评分仅使用可信的可用指标；未经独立任务标注的语义与功能保真仍为未知。')
    return report
