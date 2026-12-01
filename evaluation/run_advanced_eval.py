"""Offline CHI multi-candidate fidelity evaluation. Stdlib-only.

Usage (from project root):
  python -m evaluation.run_advanced_eval --input evaluation/sample_advanced_cases.json --out results/advanced_eval

Inputs use before/after TripDocument snapshots or a validate_patch checked dict.
Nothing in this script calls an LLM or modifies a production session.
"""
from __future__ import annotations
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from backend.fidelity_metrics import evaluate_fidelity, changed_leaf_paths
from backend.multiobjective_optimizer import optimize_candidates


def _checked(case):
    if 'checked' in case:
        return case['checked']
    before, after = case['before'], case['after']
    changes = changed_leaf_paths(before, after)
    return {
        'document': before, 'draft': after,
        'changedPaths': case.get('changedPaths', changes),
        'derivedChangedPaths': case.get('derivedChangedPaths', []),
        'effectiveScope': {'allowedPaths': case.get('allowedPaths', [])},
        'validationReport': case.get('validationReport', {}),
    }


def run(payload: dict) -> dict:
    if not isinstance(payload.get('cases'), list):
        raise ValueError('JSON requires cases: []')
    evaluations = []
    for idx, case in enumerate(payload['cases']):
        checked = _checked(case)
        evidence = evaluate_fidelity(
            checked,
            expected_paths=case.get('expectedPaths'),
            goal_checks=case.get('goalChecks'),
            functional_checks=case.get('functionalChecks'),
            layout_before=case.get('layoutBefore'), layout_after=case.get('layoutAfter'),
            viewport=case.get('viewport'),
        )
        evaluations.append({
            'id': case.get('id', f'case-{idx+1}'),
            'groupId': case.get('groupId', 'default'),
            'strategy': case.get('strategy'),
            'eligible': not evidence['paths']['unauthorized'] and
                        evidence['metrics']['structuralFit'] == 1.0 and
                        all(evidence['metrics'][k] is None or evidence['metrics'][k] == 1
                            for k in ('goalCompletion', 'functionalFit')) and
                        case.get('eligible', True),
            **evidence,
        })
    groups = defaultdict(list)
    for item in evaluations:
        groups[item['groupId']].append({'id': item['id'], 'strategy': item['strategy'],
                                        'metrics': item['metrics'], 'eligible': item['eligible']})
    ranked = {group: optimize_candidates(items) for group, items in groups.items()}
    for item in evaluations:
        matching = next((r for r in ranked[item['groupId']]['ranked'] if r['id'] == item['id']), None)
        item['ranking'] = {k: matching[k] for k in ('rank', 'front', 'topsis', 'score')} if matching else None
    return {'formalExperiment': False, 'dataNature': 'offline_input_requires_independent_validation',
            'cases': evaluations, 'rankings': ranked, 'summary': {
        'caseCount': len(evaluations),
        'eligibleCount': sum(item['eligible'] for item in evaluations),
        'unauthorizedCaseCount': sum(bool(item['paths']['unauthorized']) for item in evaluations),
        'warning': 'Sample or mock data are not results of actual user or model experiments',
    }}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True, help='JSON with cases[]')
    parser.add_argument('--out', type=Path, default=Path('results/advanced_eval'))
    args = parser.parse_args()
    output = run(json.loads(args.input.read_text(encoding='utf-8')))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out/'full_results.json').write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    columns = ['id', 'groupId', 'strategy', 'eligible', 'rank', 'front', 'score',
               'stateStability', 'componentIdentityFit', 'scopePrecision', 'scopeRecall',
               'scopeF1', 'goalCompletion', 'functionalFit', 'layoutFit',
               'structuralFit', 'changeEconomy', 'editMagnitudeEconomy', 'unauthorizedDirectCount']
    with (args.out/'metrics.csv').open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for item in output['cases']:
            writer.writerow({**{'id': item['id'], 'groupId': item['groupId'],
                                'strategy': item['strategy'], 'eligible': item['eligible']},
                             **(item['ranking'] or {}), **item['metrics'], **item['counts']})
    (args.out/'summary.json').write_text(json.dumps(output['summary'], ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'out': str(args.out), **output['summary']}, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
