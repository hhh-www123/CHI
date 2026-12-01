from copy import deepcopy
import unittest

from backend.task_oracles import read_pointer, evaluate_assertions, strict_equal, estimated_cost
from backend.layout_evidence import measure_layout
from backend.verified_fidelity import snapshot_goal_checks


class TaskOracleTests(unittest.TestCase):
    def test_pointer_escape_and_array(self):
        self.assertEqual(read_pointer({'a/b~c':[3]},'/a~1b~0c/0'),3)
        with self.assertRaises(ValueError):read_pointer({},'/bad~2')

    def test_missing_null_and_bool_not_integer(self):
        self.assertFalse(strict_equal({'x':True},{'x':1}))
        checks=evaluate_assertions({'x':None},[
            {'id':'null','path':'/x','operator':'equals','expected':None},
            {'id':'missing','path':'/y','operator':'absent'}],evidence_id='t')
        self.assertTrue(all(c['passed'] for c in checks))

    def test_goal_lifecycle_and_age(self):
        goals=[{'id':'old','path':'/x','operator':'equals','expected':1,'introducedRound':1,'endedRound':3},
               {'id':'new','path':'/x','operator':'equals','expected':2,'introducedRound':3}]
        checks=evaluate_assertions({'x':2},goals,evidence_id='t',round_number=4)
        self.assertEqual([c['id'] for c in checks],['new'])
        self.assertEqual(checks[0]['age'],1)

    def test_unknown_human_not_derived_from_valid_structure(self):
        c=evaluate_assertions({'schemaValid':True},[{'id':'p','path':'/schemaValid','operator':'human'}],evidence_id='t')[0]
        self.assertIsNone(c['passed'])

    def test_no_expression_execution_and_duplicate_ids(self):
        for items in ([{'id':'x','path':'/x','operator':'eval','expected':'1+1'}],
                      [{'id':'x','path':'/x','operator':'absent'}]*2):
            with self.assertRaises(ValueError):evaluate_assertions({},items,evidence_id='t')

    def test_numeric_unknown_not_cast_to_zero(self):
        for val in (True,float('nan'),None):
            with self.assertRaises(ValueError):evaluate_assertions({'x':val},[{'id':'n','path':'/x','operator':'lte','expected':5}],evidence_id='t')

    def test_independent_cost_arithmetic(self):
        s={'tripState':{'travelers':2,'roomCount':1,'nights':2,'hotelId':'h','days':{'d':{'stops':[{'placeId':'p'}]}}},
           'catalog':{'hotels':[{'id':'h','nightlyPrice':100}],'places':[{'id':'p','cost':20,'transportCost':10}],
                      'pricing':{'foodPerPersonDay':50}}}
        self.assertEqual(estimated_cost(s),360)
        s['requirements']=[{'id':'cost','kind':'cost_ceiling','status':'active','maxCost':359}]
        self.assertFalse(snapshot_goal_checks(s,'t')[0]['passed'])

    def test_activity_and_period_independent_raw_oracle(self):
        from backend import test_governance
        case=test_governance.GovernanceTests();case.setUp();self.addCleanup(case.doCleanups)
        from backend.requirements import component_value
        for kind in ('ActivityCard','PeriodGroup','DayCard'):
            binding=case.binding(kind=kind)
            goal={'id':kind,'kind':'keep_component','status':'active','componentId':binding['componentId'],
                  'expected':component_value(case.session,binding['componentId'])}
            s={**case.session,'requirements':[goal]}
            self.assertTrue(snapshot_goal_checks(s,'t')[0]['passed'],kind)


def geometry(x=0,width=1200):
    return {'viewport':{'width':width,'height':900},'scroll':{'top':0,'left':0},'browser':'chromium-fixture',
            'rects':{'a':{'x':x,'y':10,'width':100,'height':50},'b':{'x':20,'y':80,'width':100,'height':50}}}


class LayoutTests(unittest.TestCase):
    def test_same_geometry_zero(self):
        r=measure_layout(geometry(),geometry())
        self.assertEqual(r['value'],0);self.assertEqual(r['status'],'passed')

    def test_target_excluded_and_non_target_motion_detected(self):
        self.assertEqual(measure_layout(geometry(),geometry(30),target_ids=['a'])['value'],0)
        r=measure_layout(geometry(),geometry(30))
        self.assertEqual(r['status'],'failed');self.assertEqual(r['shiftedIds'],['a'])
        self.assertEqual(r['maxShiftPx'],30)

    def test_incompatible_conditions_unknown(self):
        self.assertIsNone(measure_layout(geometry(),geometry(width=390))['value'])
        changed=geometry();changed['scroll']['top']=30
        self.assertEqual(measure_layout(geometry(),changed)['status'],'unverified')

    def test_missing_identity_is_failure_not_zero_shift(self):
        after=geometry();del after['rects']['a']
        r=measure_layout(geometry(),after)
        self.assertEqual(r['status'],'failed');self.assertIsNone(r['value'])

    def test_nan_and_negative_rectangle_rejected(self):
        for value in (float('nan'),-1):
            after=geometry();after['rects']['a']['width']=value
            with self.assertRaises(ValueError):measure_layout(geometry(),after)

    def test_conditions_and_tolerance_cannot_be_omitted_or_nan(self):
        a=geometry();del a['browser']
        self.assertEqual(measure_layout(a,a)['status'],'unverified')
        with self.assertRaises(ValueError):measure_layout(geometry(),geometry(),tolerance_px=float('nan'))


if __name__=='__main__':unittest.main()
