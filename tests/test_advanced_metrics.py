"""Self-contained stdlib regression tests for the CHI advanced extension."""
from __future__ import annotations
from copy import deepcopy
import unittest
from backend.fidelity_metrics import evaluate_fidelity, changed_leaf_paths
from backend.multiobjective_optimizer import optimize_candidates, rerank_results

P = '/entities/activities/a/startTime'
DESC = '/entities/activities/a/description'
OTHER = '/entities/activities/b/description'


def base():
    return {'schemaVersion': '1.0', 'version': 1,
            'entities': {'activities': {'a': {'startTime': '13:00', 'description': '景点'},
                                        'b': {'startTime': '14:00', 'description': '未改动'}}},
            'ui': {'components': {'card-a': {'kind': 'ActivityCard'},
                                  'card-b': {'kind': 'ActivityCard'}}}}


def checked_for(path=P, value='13:30', allow=True):
    before = base()
    after = deepcopy(before)
    attr = path.split('/')[-1]
    act = path.split('/')[3]
    after['entities']['activities'][act][attr] = value
    changed = changed_leaf_paths(before, after)
    return {'document': before, 'draft': after, 'changedPaths': changed,
            'derivedChangedPaths': [], 'effectiveScope': {'allowedPaths': [P, DESC] if allow else [DESC]},
            'validationReport': {'schema': True, 'locks': True, 'scope': allow}}


class FidelityTests(unittest.TestCase):
    def test_independent_oracle_not_assumed(self):
        report = evaluate_fidelity(checked_for())
        self.assertIsNone(report['metrics']['goalCompletion'])
        self.assertIsNone(report['metrics']['functionalFit'])
        self.assertIsNone(report['metrics']['layoutFit'])
        self.assertIsNone(report['metrics']['scopeF1'])
        self.assertEqual(report['metrics']['stateStability'], 1)
        self.assertEqual(report['counts']['unauthorizedDirectCount'], 0)

    def test_scope_f1_oracle(self):
        report = evaluate_fidelity(checked_for(), expected_paths=[P],
                                   goal_checks=[{'id': 'goal1', 'passed': True, 'weight': 2}],
                                   functional_checks=[{'id': 'test1', 'passed': False}])
        self.assertEqual(report['metrics']['scopeF1'], 1)
        self.assertEqual(report['metrics']['goalCompletion'], 1)
        self.assertEqual(report['metrics']['functionalFit'], 0)

    def test_unauthorized_change_is_not_misclassified(self):
        report = evaluate_fidelity(checked_for(OTHER, '入侵', allow=False))
        self.assertIn(OTHER, report['paths']['unauthorized'])
        self.assertLess(report['metrics']['stateStability'], 1)

    def test_unreported_unauthorized_mutation_detected(self):
        checked = checked_for()
        checked['draft']['entities']['activities']['b']['description'] = '被偷偷修改'
        # changedPaths omits b; snapshot diff must still find it.
        report = evaluate_fidelity(checked)
        self.assertIn(OTHER, report['paths']['unauthorized'])

    def test_layout_requires_measurements(self):
        before = {'card-a': {'x': 0, 'y': 0, 'width': 100, 'height': 80}}
        after = {'card-a': {'x': 0, 'y': 50, 'width': 100, 'height': 80}}
        result = evaluate_fidelity(checked_for(), layout_before=before, layout_after=after,
                                   viewport={'width': 800, 'height': 600})
        self.assertTrue(0 < result['metrics']['layoutFit'] < 1)

    def test_no_change_oracle(self):
        checked = checked_for()
        checked['draft'] = deepcopy(checked['document'])
        checked['changedPaths'] = []
        report = evaluate_fidelity(checked, expected_paths=[P])
        self.assertEqual(report['metrics']['scopeRecall'], 0)


class OptimizerTests(unittest.TestCase):
    def test_pareto_priority_and_missing_evidence(self):
        report = optimize_candidates([
            {'id': 'best', 'metrics': {'stateStability': 1.0, 'changeEconomy': .9}},
            {'id': 'weak', 'metrics': {'stateStability': .8, 'changeEconomy': .5}},
            {'id': 'unrated', 'metrics': {'stateStability': .9, 'changeEconomy': .8}},
        ])
        self.assertEqual(report['ranked'][0]['id'], 'best')
        self.assertEqual(report['ranked'][0]['front'], 1)
        self.assertEqual(report['ranked'][-1]['id'], 'weak')
        self.assertNotIn('functionalFit', report['objectiveKeys'])

    def test_conflicting_objectives_same_front(self):
        report = optimize_candidates([
            {'id': 'a', 'metrics': {'stateStability': 1., 'changeEconomy': 0.}},
            {'id': 'b', 'metrics': {'stateStability': 0., 'changeEconomy': 1.}},
        ])
        self.assertEqual({item['front'] for item in report['ranked']}, {1})

    def test_rerank_compatible_api_shape(self):
        checked1 = checked_for(P, '13:15')
        checked2 = checked_for(DESC, '慢慢体验，注意休息')
        accepted = [{'strategy': 'minimal_change', 'checked': checked1},
                    {'strategy': 'experience_first', 'checked': checked2}]
        results = [{'candidateId': 'c1', 'strategy': 'minimal_change',
                    'evaluation': {'score': .7, 'metrics': {'semanticFit': .8}, 'evidence': []}},
                   {'candidateId': 'c2', 'strategy': 'experience_first',
                    'evaluation': {'score': .6, 'metrics': {'semanticFit': .4}, 'evidence': []}}]
        report = rerank_results(results, accepted)
        self.assertEqual(len(report['ranked']), 2)
        self.assertIn('advanced', results[0]['evaluation'])
        self.assertEqual(results[0]['evaluation']['legacyScore'], .7)


if __name__ == '__main__':
    unittest.main()
