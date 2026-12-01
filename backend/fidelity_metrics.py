"""Measured candidate fidelity signals for CHI TripDocument.

Stdlib-only and read-only. It does NOT replace CHI's authoritative
patch_guard.validate_patch(), Schema or lock enforcement.

A score is None when independent evidence is missing. In particular, passing
Schema/locks is not proof of functional, semantic or visual fidelity.
"""
from __future__ import annotations

from math import hypot, isfinite
from difflib import SequenceMatcher
from typing import Any, Mapping
import re


def _pointer_escape(value: str) -> str:
    return str(value).replace('~', '~0').replace('/', '~1')


def flatten_leaves(value: Any, prefix: str = '') -> dict[str, Any]:
    """Map leaf JSON Pointers to values. Empty containers are leaves."""
    if isinstance(value, dict) and value:
        result = {}
        for key, child in value.items():
            result.update(flatten_leaves(child, prefix + '/' + _pointer_escape(key)))
        return result
    if isinstance(value, list) and value:
        result = {}
        for index, child in enumerate(value):
            result.update(flatten_leaves(child, prefix + '/' + str(index)))
        return result
    return {prefix: value}


def _same(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def changed_leaf_paths(before: Any, after: Any) -> list[str]:
    """Leaf-level difference. Both added and deleted paths are counted."""
    left, right = flatten_leaves(before), flatten_leaves(after)
    return sorted(path for path in left.keys() | right.keys()
                  if path not in left or path not in right or not _same(left[path], right[path]))


def _is_in(path: str, ancestors: set[str]) -> bool:
    return any(path == root or path.startswith(root + '/') for root in ancestors)


def _valid_pointer(path):
    return isinstance(path, str) and path.startswith('/') and not re.search(r'~(?![01])', path)


def _ratio(passed: int, total: int) -> float | None:
    return passed / total if total else None


def _validated_checks(items: Any, label: str) -> float | None:
    """Trusted human/test-oracle checks ONLY; returns None for missing evidence."""
    if items is None:
        return None
    if not isinstance(items, list):
        raise ValueError(f'{label} must be a list')
    total = success = 0.0
    for item in items:
        if not isinstance(item, dict) or type(item.get('passed')) is not bool:
            raise ValueError(f'{label} entries require a boolean passed')
        weight = item.get('weight', 1.0)
        if (not isinstance(weight, (int, float)) or isinstance(weight, bool)
                or not isfinite(weight) or weight <= 0):
            raise ValueError(f'{label} weight must be positive and finite')
        total += weight
        if item['passed']:
            success += weight
    return _ratio(success, total)


def _layout_shift(before: Any, after: Any, viewport: Any) -> dict[str, Any]:
    """Normalized rectangle displacement, NOT Google's CLS metric.

    Rects: {componentId: {x,y,width,height}} in CSS pixels. Collect both
    snapshots using the same viewport and identical component identities.
    """
    if before is None or after is None or viewport is None:
        return {'layoutFit': None, 'layoutShift': None, 'matched': 0, 'missing': None,
                'evidence': '未提供同一 viewport 的前后 DOM bounding boxes'}
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ValueError('layout rects must be objects')
    try:
        width = float(viewport['width'])
        height = float(viewport['height'])
    except (KeyError, TypeError, ValueError):
        raise ValueError('viewport must include width and height') from None
    if not (isfinite(width) and isfinite(height) and width > 0 and height > 0):
        raise ValueError('viewport dimensions must be finite positive numbers')
    ids = set(before) | set(after)
    if not ids:
        return {'layoutFit': None, 'layoutShift': None, 'matched': 0, 'missing': 0,
                'evidence': '没有可比较组件'}
    diagonal = hypot(width, height)
    penalties = []
    for cid in sorted(ids):
        if cid not in before or cid not in after:
            penalties.append(1.0)  # component disappeared / appeared
            continue
        rects = []
        for rect in (before[cid], after[cid]):
            try:
                x, y = float(rect['x']), float(rect['y'])
                w, h = float(rect['width']), float(rect['height'])
            except (KeyError, TypeError, ValueError):
                raise ValueError(f'Invalid rect for {cid}') from None
            if not all(isfinite(v) for v in (x, y, w, h)) or w < 0 or h < 0:
                raise ValueError(f'Non-finite/negative rect for {cid}')
            rects.append((x, y, w, h))
        a, b = rects
        center_distance = hypot((a[0]+a[2]/2) - (b[0]+b[2]/2),
                                (a[1]+a[3]/2) - (b[1]+b[3]/2)) / diagonal
        size_distance = hypot(a[2]-b[2], a[3]-b[3]) / diagonal
        penalties.append(min(1.0, (center_distance + size_distance) / 2))
    shift = sum(penalties) / len(penalties)
    return {'layoutFit': round(1-shift, 6), 'layoutShift': round(shift, 6),
            'matched': len(set(before) & set(after)),
            'missing': len(set(before) ^ set(after)),
            'evidence': '相同 viewport 组件矩形归一化差异（非 CLS）'}


def _change_magnitude_economy(before: dict, after: dict, changed: set[str]) -> float:
    """Real difference-size proxy (not user satisfaction or travel efficiency)."""
    if not changed:
        return 1.0
    left, right = flatten_leaves(before), flatten_leaves(after)
    values = []
    for path in changed:
        a, b = left.get(path), right.get(path)
        if path.endswith('/startTime') and isinstance(a, str) and isinstance(b, str):
            try:
                ah, am = map(int, a.split(':'))
                bh, bm = map(int, b.split(':'))
                delta = abs((ah*60+am) - (bh*60+bm))
                values.append(min(1.0, delta/180.0))
                continue
            except (ValueError, TypeError):
                pass
        if path.endswith('/description') and isinstance(a, str) and isinstance(b, str):
            values.append(1.0 - SequenceMatcher(None, a, b, autojunk=True).ratio())
        else:
            values.append(1.0)
    return round(1.0 - sum(values)/len(values), 6)


def _identity_rate(before: dict, after: dict) -> float | None:
    a = before.get('ui', {}).get('components', {})
    b = after.get('ui', {}).get('components', {})
    if not isinstance(a, dict) or not isinstance(b, dict):
        return None
    if not a and not b:
        return None
    # Strict identity means identical registered component IDs and kinds.
    union = set(a) | set(b)
    correct = sum(cid in a and cid in b and all(a[cid].get(k) == b[cid].get(k) for k in ('kind', 'entityId', 'parentId'))
                  for cid in union)
    return _ratio(correct, len(union))


def evaluate_fidelity(checked: Mapping[str, Any], *, expected_paths: list[str] | None = None,
                      goal_checks: list[dict] | None = None,
                      functional_checks: list[dict] | None = None,
                      layout_before: dict | None = None,
                      layout_after: dict | None = None,
                      viewport: dict | None = None) -> dict[str, Any]:
    """Evaluate one *validated* candidate's before and after TripDocuments.

    expected_paths and goal/functional checks MUST come from an independent
    task oracle, not an LLM's self evaluation. When not provided, those
    metrics are explicitly null rather than fabricated.
    """
    before, after = checked['document'], checked['draft']
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ValueError('checked.document and checked.draft must be objects')
    scope = checked.get('effectiveScope') or {}
    allowed_paths = set(scope.get('allowedPaths') or [])
    if any(not _valid_pointer(path) for path in allowed_paths):
        raise ValueError('allowedPaths must be JSON pointer strings')
    actual_paths = set(changed_leaf_paths(before, after))
    declared_paths = set(checked.get('changedPaths') or [])
    # checked.changedPaths may include parent-level structural diffs; the
    # trusted guard is authoritative for direct/derived change classification.
    derived = set(checked.get('derivedChangedPaths') or [])
    # Server derivatives are exact leaves, never subtree permission grants.
    if any(not _valid_pointer(p) for p in derived):
        raise ValueError('derivedChangedPaths must be JSON pointers')
    derived &= actual_paths
    direct_declared = declared_paths - derived
    # Treat any unexpected actual difference as direct/unauthorized unless
    # the authoritative server identified it as a derived presentation change.
    # This also catches unreported mutations (not just declared paths).
    direct_actual = actual_paths - derived
    direct_actual |= direct_declared
    unauthorized = sorted(p for p in direct_actual if not _is_in(p, allowed_paths))
    left, right = flatten_leaves(before), flatten_leaves(after)
    # Exclude exactly authorized and service-derived fields from preservation
    # accounting: changing a permitted time can legitimately change period.
    protected = (left.keys() | right.keys())
    protected = [p for p in protected if not _is_in(p, allowed_paths) and p not in derived]
    preserved = sum(p in left and p in right and _same(left[p], right[p]) for p in protected)
    retained = _ratio(preserved, len(protected))
    measured_identity = _identity_rate(before, after)
    expected = set(expected_paths) if expected_paths is not None else None
    if expected is not None:
        if any(not _valid_pointer(p) for p in expected):
            raise ValueError('expected_paths requires JSON pointers')
        tp = len(expected & direct_actual)
        precision = tp / len(direct_actual) if direct_actual else (1.0 if not expected else 0.0)
        recall = tp / len(expected) if expected else (1.0 if not direct_actual else 0.0)
        f1 = 2*precision*recall/(precision+recall) if precision+recall else 0.0
    else:
        precision = recall = f1 = None
    structural = checked.get('validationReport') or {}
    struct_values = [v for v in structural.values() if type(v) is bool]
    schema_pass = all(struct_values) if struct_values else None
    edit_economy = 1.0-min(1.0, len(direct_actual)/max(1, len(allowed_paths)))
    layout = _layout_shift(layout_before, layout_after, viewport)
    return {
        'metrics': {
            'stateStability': retained,
            'componentIdentityFit': measured_identity,
            'scopePrecision': precision,
            'scopeRecall': recall,
            'scopeF1': f1,
            'goalCompletion': _validated_checks(goal_checks, 'goal_checks'),
            'functionalFit': _validated_checks(functional_checks, 'functional_checks'),
            'layoutFit': layout['layoutFit'],
            'structuralFit': 1.0 if schema_pass else (0.0 if schema_pass is False else None),
            'changeEconomy': round(edit_economy, 6),
            'editMagnitudeEconomy': _change_magnitude_economy(before, after, direct_actual),
        },
        'counts': {
            'changedLeafCount': len(actual_paths),
            'directChangedCount': len(direct_actual),
            'derivedChangedCount': len(derived),
            'unauthorizedDirectCount': len(unauthorized),
            'protectedLeafCount': len(protected),
            'preservedLeafCount': preserved,
        },
        'paths': {'directChanged': sorted(direct_actual),
                  'unauthorized': unauthorized, 'derived': sorted(derived)},
        'layout': layout,
        'notes': [
            'goalCompletion/functionalFit/scopeF1 等指标无独立真值时为 null。',
            'structuralFit 只表示已传入的后端校验通过，不是端到端功能测试。',
            'stateStability 仅统计结构化 TripDocument 叶子字段，不替代业务快照保真验证。',
            'layoutFit 仅为可选 DOM 矩形位移代理，不是截图视觉相似度/CLS。',
            'editMagnitudeEconomy 是时间/文本/地点编辑幅度的规则化差异代理。',
        ],
    }
