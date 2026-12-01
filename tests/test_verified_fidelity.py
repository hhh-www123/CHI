"""Adversarial evidence contracts, independent of candidate self-evaluation."""
from copy import deepcopy
import unittest

from backend.fidelity_metrics import changed_leaf_paths, evaluate_fidelity
from backend.multiobjective_optimizer import optimize_candidates, rerank_results
from backend.verified_fidelity import assertion_rate, build_evidence
from backend.trip_document import normalize_editor_state, component_registry
from backend.patch_guard import validate_patch
from backend.fidelity import compute_fidelity
from backend.versioning import payload_snapshot
from backend.app import initial_payload
from tests.test_advanced_metrics import checked_for


def fixture():
    return normalize_editor_state({'id':'verified-test-fixture','version':1, **initial_payload()})


class EvidenceTests(unittest.TestCase):
    def test_unknown_is_not_success_and_coverage_is_explicit(self):
        result = assertion_rate([{'passed':True,'source':'oracle','evidenceId':'a'},
                                 {'passed':None,'source':'unknown','evidenceId':'b'}], 'oracle', 'round1')
        self.assertEqual(result['value'], 1)
        self.assertEqual(result['coverage'], .5)
        self.assertEqual(result['unknownCount'], 1)
        self.assertEqual(result['status'], 'unverified')
        self.assertEqual(assertion_rate([], 'none', 'r')['status'], 'unverified')

    def test_checks_require_traceable_provenance_and_bool(self):
        for checks in ([{'passed':True}], [{'passed':1,'source':'x','evidenceId':'x'}]):
            with self.assertRaises(ValueError):
                assertion_rate(checks, 'x', 'x')

    def test_schema_does_not_establish_semantic_functional_or_layout_truth(self):
        state = fixture()
        e = build_evidence(state, state, {'checks':[{'name':'schema','passed':True}]})
        for key in ('goalCompletionRate','functionalRegressionRate','layoutNonTargetShift','unauthorizedChangeCount'):
            self.assertIsNone(e['metrics'][key]['value'])

    def test_derived_claim_requires_exact_expected_leaf_value(self):
        before = fixture()
        after = deepcopy(before)
        after['tripState']['days']['day1']['note'] = 'tampered'
        pointer = '/tripState/days/day1/note'
        e = build_evidence(before, after, {}, authorization={'directPaths':[], 'derivedValues':{pointer:'expected'},'source':'oracle'})
        self.assertEqual(e['metrics']['unauthorizedChangeCount']['value'], 1)
        self.assertLess(e['metrics']['protectedStateRetentionRate']['value'], 1)

    def test_derived_parent_is_not_a_subtree_exemption(self):
        c = checked_for()
        c['derivedChangedPaths'] = ['/entities']
        c['effectiveScope']['allowedPaths'] = []
        self.assertGreater(evaluate_fidelity(c)['counts']['unauthorizedDirectCount'], 0)

    def test_deleted_null_and_array_reordering_are_detected(self):
        self.assertEqual(changed_leaf_paths({'a':None},{}), ['', '/a'])
        self.assertEqual(changed_leaf_paths({'a':[1,2]},{'a':[2,1]}), ['/a/0','/a/1'])
        self.assertEqual(changed_leaf_paths({'a/b~c':1},{'a/b~c':2}), ['/a~1b~0c'])

    def test_keep_hotel_oracle_detects_failure_and_preference_unknown(self):
        before = fixture()
        before['requirements'] = [
            {'id':'hotel','status':'active','kind':'keep_hotel','expected':before['tripState']['hotelId']},
            {'id':'p','status':'active','kind':'preference'}]
        after = deepcopy(before)
        from backend.domain import session_catalog
        after['tripState']['hotelId'] = next(h['id'] for h in session_catalog(before)['hotels'] if h['id'] != before['tripState']['hotelId'])
        e = build_evidence(before, after, {})
        self.assertEqual(e['metrics']['activeGoalRetentionRate']['value'], 0)
        self.assertEqual(e['verifiedGoals'], 1)
        self.assertEqual(e['unknownGoals'], ['p'])

    def test_manual_review_never_leaks_into_later_version(self):
        before = fixture()
        before['requirements'] = [{'id':'p','status':'active','kind':'preference'}]
        before['requirementReviews'] = [{'targetVersion':1,'requirementId':'p','verdict':'satisfied'}]
        after = deepcopy(before)
        after['version'] = 2
        e = build_evidence(before, after, {})
        self.assertIsNone(e['metrics']['activeGoalRetentionRate']['value'])

    def test_retired_goal_is_excluded_but_ledger_is_preserved(self):
        state = fixture()
        state['requirements'] = [{'id':'old','status':'superseded','kind':'preference'},
                                 {'id':'new','status':'retired','kind':'preference'}]
        e = build_evidence(state, state, {})
        self.assertEqual(e['activeGoals'], 0)
        self.assertEqual(len(state['requirements']), 2)

    def test_time_period_and_route_derivatives_do_not_exempt_hidden_change(self):
        before = fixture()
        before['routeData'] = {'day-3':{'status':'fixture','nested':{'value':True}}}
        cards = [b for b in component_registry(before).values() if b['dayKey']=='day3' and b['kind']=='ActivityCard']
        card = cards[-1]
        aid = card['entityId']
        patch = [{'op':'replace','path':'/entities/activities/'+aid+'/startTime','value':'23:00'}]
        checked = validate_patch(before,[card['componentId']],patch,['startTime'])
        after = {**deepcopy(before), **checked['payload'], 'version':2}
        audit = {'selectedComponentIds':[card['componentId']], 'allowedPaths':checked['effectiveScope']['allowedPaths'],'patch':patch}
        legacy = compute_fidelity(before,after,'restricted_patch',audit)
        auth = legacy['verifiedAuthorization']
        clean = build_evidence(before,after,legacy,authorization=auth)
        self.assertEqual(clean['metrics']['unauthorizedChangeCount']['value'], 0)
        self.assertTrue(any(p.startswith('/routeData') for p in auth['derivedValues']))
        after['tripState']['days']['day1']['note'] = 'attack'
        bad = build_evidence(before,after,legacy,authorization=auth)
        self.assertIn('/tripState/days/day1/note', [d['path'] for d in bad['authorizedDiff'] if d['classification']=='unauthorized'])

    def test_identity_compares_relationship_and_entity_not_only_ID_set(self):
        c = checked_for()
        c['draft']['ui']['components']['card-a']['parentId'] = 'different'
        self.assertLess(evaluate_fidelity(c)['metrics']['componentIdentityFit'], 1)

    def test_malformed_pointer_rejected(self):
        c = checked_for()
        c['effectiveScope']['allowedPaths'] = ['/bad~2escape']
        with self.assertRaises(ValueError):
            evaluate_fidelity(c)

    def test_corrupt_snapshot_retains_failure_evidence(self):
        before = fixture()
        after = deepcopy(before)
        after['tripState']['days']['day1']['stops'][0]['placeId'] = 'nonexistent'
        legacy = compute_fidelity(before,after,'restricted_patch',{})
        self.assertFalse(legacy['checks'][0]['passed'])
        evidence = build_evidence(before,after,legacy,authorization={'directPaths':[]})
        self.assertGreater(evidence['metrics']['unauthorizedChangeCount']['value'],0)
        self.assertIsNone(evidence['metrics']['componentIdentityRetention']['value'])


class ShadowTests(unittest.TestCase):
    def test_legacy_score_method_metrics_order_unchanged(self):
        values = [{'candidateId':'one','strategy':'minimal_change','evaluation':{'score':.7,'method':'rules-v1','metrics':{'semanticFit':.8}}}]
        original = deepcopy(values)
        rerank_results(values,[{'strategy':'minimal_change','checked':checked_for()}])
        for key in ('score','method','metrics'):
            self.assertEqual(values[0]['evaluation'][key],original[0]['evaluation'][key])
        self.assertTrue(values[0]['evaluation']['advanced']['shadowOnly'])

    def test_known_goal_failure_cannot_win_by_economy(self):
        result = optimize_candidates([
            {'id':'tiny','eligible':True,'metrics':{'goalCompletion':0,'changeEconomy':1}},
            {'id':'complete','eligible':True,'metrics':{'goalCompletion':1,'changeEconomy':0}}])
        self.assertEqual([r['id'] for r in result['ranked']],['complete'])

    def test_hard_rejection_cannot_be_reversed(self):
        for bad in ({'structuralFit':0,'changeEconomy':1}, {'functionalFit':0,'changeEconomy':1}):
            result = optimize_candidates([{'id':'bad','eligible':True,'metrics':bad},
                                          {'id':'denied','eligible':False,'metrics':{'changeEconomy':1}}])
            self.assertEqual(result['ranked'], [])

    def test_single_tied_missing_and_weights_are_deterministic(self):
        records = [{'id':i,'metrics':{'stateStability':1,'goalCompletion':None}} for i in ('b','a')]
        result = optimize_candidates(records)
        self.assertEqual([r['id'] for r in result['ranked']],['a','b'])
        self.assertNotIn('goalCompletion', result['objectiveKeys'])
        self.assertEqual(optimize_candidates(records),result)
        self.assertEqual(optimize_candidates(records[:1])['ranked'][0]['score'],.5)
        for weights in ({}, {'x':0},{'x':float('nan')},{'x':True},{'x':-1}):
            with self.assertRaises(ValueError):
                optimize_candidates(records,weights)

    def test_duplicate_ids_rejected(self):
        with self.assertRaises(ValueError):
            optimize_candidates([{'id':'same','metrics':{}},{'id':'same','metrics':{}}])


class CorrectForgettingAPITests(unittest.TestCase):
    def helper(self):
        # Reuse the isolated API fixture, without duplicating its test class.
        from backend import test_governance
        case = test_governance.GovernanceTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def test_replaced_hotel_protection_really_stops_blocking_new_hotel(self):
        case = self.helper()
        goal = case.update_goal(kind='keep_hotel', text='保留酒店')
        old_hotel = case.session['tripState']['hotelId']
        other = next(h['id'] for h in case.session['catalog']['hotels'] if h['id'] != old_hotel)
        def change():
            return case.client.patch(case.url+'/direct',json={'baseVersion':case.session['version'],'kind':'hotel','value':other})
        self.assertEqual(change().status_code,422)
        replacement = case.update_goal(action='replace',requirementId=goal['id'],kind='preference',text='允许更换酒店')
        response = change()
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['tripState']['hotelId'],other)
        self.assertEqual(response.json()['requirements'][0]['supersededBy'],replacement['id'])

    def test_retired_component_protection_stops_blocking_scoped_candidate(self):
        case = self.helper()
        goal = case.update_goal(kind='keep_component',componentId=case.binding()['componentId'],text='保留第三天')
        request = {'selectedComponentIds':[case.binding()['componentId']],'instruction':'安排轻松一些','agentMode':'mock'}
        blocked = case.client.post(case.url+'/edits/candidates',json={'baseVersion':case.session['version'],**request})
        self.assertEqual(blocked.status_code,422)
        case.update_goal(action='retire',requirementId=goal['id'])
        response = case.client.post(case.url+'/edits/candidates',json={'baseVersion':case.session['version'],**request})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(case.session['requirements'][0]['status'],'retired')


if __name__ == '__main__':
    unittest.main()
