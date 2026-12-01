"""Versioned evidence adapter. No ranking, model calls or state writes.

Task and functional assertions are supplied by independent test runners, never
inferred from a valid patch. Product reports deliberately leave those unknown.
"""
from functools import lru_cache
import platform
from pathlib import Path
import subprocess
import hashlib
from importlib.metadata import version, PackageNotFoundError

from .fidelity_metrics import flatten_leaves, changed_leaf_paths

METHOD_VERSION = 'snapshot-oracle-v2'


@lru_cache(maxsize=1)
def provenance():
    root = Path(__file__).resolve().parents[1]
    def git(*args):
        try:
            return subprocess.check_output(['git', *args], cwd=root, text=True, stderr=subprocess.DEVNULL).strip()
        except (OSError, subprocess.CalledProcessError):
            return None
    files = ('backend/fidelity.py', 'backend/fidelity_metrics.py', 'backend/verified_fidelity.py',
             'backend/multiobjective_optimizer.py', 'backend/governance_api.py', 'evaluation/run_verified_fidelity.py',
             'backend/task_oracles.py','backend/layout_evidence.py','evaluation/run_fidelity_matrix.py')
    dependencies = {}
    for name in ('fastapi','httpx','jsonschema','uvicorn','pydantic'):
        try:
            dependencies[name] = version(name)
        except PackageNotFoundError:
            dependencies[name] = None
    return {'gitSHA': git('rev-parse', 'HEAD'), 'workingTreeDirty': bool(git('status', '--porcelain')),
            'sourceHashes': {p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in files if (root/p).exists()},
            'environment': {'python': platform.python_version(), 'platform': platform.system(), 'dependencies': dependencies},
            'methodVersion': METHOD_VERSION, 'formalExperiment': False}


def measure(value, source, evidence_id, *, passed=None, reason='', **counts):
    status = 'unverified' if value is None else ('failed' if passed is False else 'passed')
    return {'value': value, 'status': status, 'source': source, 'evidenceId': evidence_id,
            'methodVersion': METHOD_VERSION, 'reason': reason, **counts}


def assertion_rate(checks, source, evidence_id):
    checks = checks or []
    for check in checks:
        if check.get('passed') is not None and type(check['passed']) is not bool:
            raise ValueError('passed must be bool or null')
        if not check.get('evidenceId') or not check.get('source'):
            raise ValueError('assertions require source and evidenceId')
    known = [c for c in checks if type(c.get('passed')) is bool]
    success = sum(c['passed'] for c in known)
    value = success / len(known) if known else None
    result = measure(value, source, evidence_id, passed=success == len(known),
                   reason='' if known else '缺少独立执行断言；结构校验不代替此指标',
                   passedCount=success, total=len(known), unknownCount=len(checks)-len(known),
                   coverage=len(known)/len(checks) if checks else None)
    if len(known) < len(checks) and success == len(known):
        result.update(status='unverified', reason='仅已核验子集通过；含未知断言，整体尚未验证')
    return result


def snapshot_goal_checks(after, evidence_id):
    """Small independent read-only oracle; no calls to requirement guards.

    Structured checks read raw snapshots independently of requirement guards.
    Component identity lookup is shared and explicitly disclosed in the source.
    Version-bound human reviews can verify preferences, never later versions.
    """
    checks = []
    for goal in after.get('requirements', []):
        if goal['status'] != 'active':
            continue
        passed, source = None, 'missing_independent_oracle'
        if goal['kind'] == 'keep_hotel':
            passed = after['tripState']['hotelId'] == goal['expected']
            source = 'independent_raw_snapshot_equality'
        elif goal['kind'] == 'keep_component':
            # Day IDs map to a stable metadata seed, not to the display label.
            from .trip_document import component_registry
            from fastapi import HTTPException
            try:
                binding = component_registry(after).get(goal.get('componentId'), {})
                if binding:
                    from .task_oracles import component_snapshot, strict_equal
                    passed = strict_equal(component_snapshot(after,binding,component_registry(after)),goal['expected'])
                    source = 'raw_component_snapshot_equality_shared_id_lookup'
                else:
                    passed,source = False,'missing_component_identity'
            except (HTTPException, KeyError, TypeError, ValueError):
                source = 'corrupt_snapshot_or_missing_identity'
        elif goal['kind'] == 'cost_ceiling':
            from .task_oracles import estimated_cost
            try:
                passed = estimated_cost(after) <= goal['maxCost']
                source = 'independent_persisted_catalog_arithmetic_not_actual_spend'
            except (KeyError,ValueError,TypeError,StopIteration):
                source = 'missing_or_invalid_persisted_prices'
        review = next((r for r in reversed(after.get('requirementReviews', []))
                       if r['targetVersion'] == after.get('version') and r['requirementId'] == goal['id']), None)
        if goal['kind'] == 'preference' and review:
            passed, source = review['verdict'] == 'satisfied', 'version_bound_human_review'
        checks.append({'id': goal['id'], 'passed': passed, 'source': source,
                       'evidenceId': evidence_id + '/goals/' + goal['id']})
    return checks


def build_evidence(before, after, legacy, *, goal_checks=None, history_checks=None,
                   functional_checks=None, authorization=None, latency_ms=None, layout=None):
    """authorization uses payloadSnapshot pointers and exact derived values.

    Callers must obtain it from recorded user authorization/replayed guard or a
    frozen task, not candidate claims. Missing historical authorization stays null.
    """
    from .versioning import payload_snapshot
    ref = f"version:{after.get('version', '?')}"
    historical = history_checks if history_checks is not None else snapshot_goal_checks(after, ref)
    metrics = {
        'goalCompletionRate': assertion_rate(goal_checks, 'independent_task_oracle', ref),
        'activeGoalRetentionRate': assertion_rate(historical, 'independent_snapshot_or_human_oracle', ref),
        'functionalRegressionRate': assertion_rate(functional_checks, 'executed_API_or_browser_assertions', ref),
        'layoutNonTargetShift': measure(None, 'same_viewport_DOM_measurement', ref,
                                      reason='没有同视口同组件的前后 DOM 几何证据；不是 CLS'),
    }
    if not historical:
        metrics['activeGoalRetentionRate'].update(status='not_applicable', reason='该版本没有活跃持续目标')
    if layout is not None:
        from .layout_evidence import measure_layout
        metrics['layoutNonTargetShift'] = measure_layout(layout.get('before'),layout.get('after'),
            target_ids=layout.get('targetIds',[]),evidence_id=layout.get('evidenceId',ref+'/layout'))
    diffs, classifications, identity_changes = [], [], []
    unauthorized, protected, preserved = None, None, None
    identity_rate = None
    if before is not None:
        old, new = payload_snapshot(before), payload_snapshot(after)
        left, right = flatten_leaves(old), flatten_leaves(new)
        diffs = [{'path': p, 'before': left.get(p), 'after': right.get(p),
                  'beforeExists': p in left, 'afterExists': p in right}
                 for p in changed_leaf_paths(old, new)]
        if authorization is not None:
            from .patch_guard import decode_pointer
            direct = authorization.get('directPaths', [])
            derived = authorization.get('derivedValues', {})
            for p in [*direct, *derived]:
                decode_pointer(p)
            def inside(path):
                return any(path == p or path.startswith(p + '/') for p in direct)
            # Derived claims exempt only this exact leaf with the replayed value.
            def verified_derived(path):
                return path in derived and ((path not in right and derived[path] == {'absent': True}) or
                                           (path in right and type(right[path]) is type(derived[path]) and right[path] == derived[path]))
            for change in diffs:
                p = change['path']
                category = 'direct' if inside(p) else ('derived' if verified_derived(p) else 'unauthorized')
                classifications.append({**change, 'classification': category,
                                        'basis': authorization.get('source', 'unknown')})
            unauthorized = [c['path'] for c in classifications if c['classification'] == 'unauthorized']
            protected = [p for p in left.keys() | right.keys() if not inside(p) and not verified_derived(p)]
            preserved = sum(p in left and p in right and type(left[p]) is type(right[p]) and left[p] == right[p] for p in protected)
        from .trip_document import to_trip_document
        from fastapi import HTTPException
        try:
            a, b = (to_trip_document(s)['ui']['components'] for s in (before, after))
            identity_changes = [p for p in sorted(a.keys() | b.keys())
                                if p not in a or p not in b or
                                any(a[p].get(k) != b[p].get(k) for k in ('kind', 'entityId', 'parentId'))]
            identity_rate = 1-len(identity_changes)/len(a.keys() | b.keys()) if a or b else None
        except (HTTPException, ValueError, KeyError, TypeError):
            # A corrupted snapshot is evidence, not a reason to lose the report.
            identity_changes = ['projection_invalid_identity_unverified']
    metrics.update({
        'unauthorizedChangeCount': measure(len(unauthorized) if unauthorized is not None else None,
            'snapshot_diff_with_authorization', ref, passed=not unauthorized,
            reason='' if authorization else '缺少独立授权或可信重放证据'),
        'protectedStateRetentionRate': measure(preserved/len(protected) if protected else None,
            'full_payload_leaf_diff', ref, passed=preserved == len(protected) if protected else None,
            denominator=len(protected) if protected is not None else None, preserved=preserved),
        'componentIdentityRetention': measure(identity_rate, 'component_ID_kind_entity_parent_diff', ref,
            passed=not identity_changes, reason='关系变化独立报告；合法跨时段移动也可能改变 parentId'),
    })
    if authorization is not None and protected == []:
        metrics['protectedStateRetentionRate'].update(status='not_applicable',reason='本轮明确授权覆盖全部持久字段，保护分母为零')
    return {'format': 'verified-fidelity-v2', **provenance(), 'metrics': metrics,
            'activeGoals': len(historical), 'verifiedGoals': sum(type(c.get('passed')) is bool for c in historical),
            'unknownGoals': [c['id'] for c in historical if c.get('passed') is None],
            'goalChecks': goal_checks or [], 'historyChecks': historical, 'functionalChecks': functional_checks or [],
            'structuralChecks': legacy.get('checks', []), 'snapshotDiff': diffs,
            'authorizedDiff': classifications, 'authorization': authorization,
            'identityChanges': identity_changes, 'latencyMs': latency_ms, 'tokenUsage': None, 'costEstimate': None}
