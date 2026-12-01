"""Nonformal, key-free API experiment on a real Hangzhou three-day fixture.

python -m evaluation.run_verified_fidelity --out results/drafts/verified-run-1
The output directory must not exist. All SQLite state is temporary.
"""
from contextlib import ExitStack
from copy import deepcopy
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import tempfile
from time import perf_counter
from unittest.mock import patch
from uuid import UUID


def assertion(identifier, passed, ref, source='independent_task_assertion'):
    return {'id': identifier, 'passed': passed, 'source': source, 'evidenceId': ref + '/' + identifier}


def run(on_progress=None):
    # Set before importing the app: never open a personal DB or integrations.
    with tempfile.TemporaryDirectory(prefix='chi-verified-') as temporary, ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {
            'TRAVEL_GENUI_DATA_DIR': temporary, 'TRAVEL_ENV_FILE': str(Path(temporary)/'absent.env'),
            'AGENT_MODE': 'demo', 'CANDIDATE_AGENT_MODE': 'mock', 'LLM_API_KEY': '',
            'DEEPSEEK_API_KEY': '', 'AMAP_KEY': '', 'AGENT_REQUESTS_PER_MINUTE': '1000'}))
        from fastapi.testclient import TestClient
        from backend import app as host, access, candidate_api, candidate_agent, governance_api
        from backend.config import Settings
        from backend.persistence import Store
        from backend.fidelity import compute_fidelity
        from backend.verified_fidelity import build_evidence, provenance
        from backend.versioning import payload_snapshot, SNAPSHOT_KEYS
        from backend.patch_guard import validate_patch
        from backend.multiobjective_optimizer import rerank_results, optimize_candidates
        from backend.fidelity_metrics import changed_leaf_paths
        settings = Settings(agent_mode='demo', candidate_agent_mode='mock', requests_per_minute=1000)
        for owner in (host, access, candidate_api, candidate_agent):
            stack.enter_context(patch.object(owner, 'get_settings', return_value=settings))
        stack.enter_context(patch.object(host, 'store', Store(Path(temporary))))
        serial = iter(range(100, 500))
        stack.enter_context(patch.object(governance_api, 'uuid4', side_effect=lambda: UUID(int=next(serial))))
        with access._bucket_lock:
            access._buckets.clear()
        client = stack.enter_context(TestClient(host.app))
        with patch.object(host, 'uuid4', return_value=UUID(int=1)):
            response = client.post('/api/demo-sessions', json={'city': '杭州', 'startDate': '2026-12-10',
                'dayCount': 3, 'travelers': 2, 'budgetLimit': 6000, 'preferences': ''})
        assert response.status_code == 200, response.text
        session = response.json()
        url = '/api/sessions/' + session['id']
        initial = payload_snapshot(host.store.get(session['id']))
        original_hotel = session['tripState']['hotelId']
        original_day = deepcopy(session['tripState']['days']['day1'])
        rows, negatives, comparisons = [], [], []
        task_expectations = {}

        def checkpoint():
            if on_progress:
                on_progress({'status':'running','formalExperiment':False,'fixture':True,
                             'fixtureInitialState':initial,'rounds':rows,'negativeCases':negatives})

        def current():
            return client.get(url).json()

        def binding(day, kind='ActivityCard'):
            return next(b for b in session['componentRegistry'].values() if b['dayKey'] == day and b['kind'] == kind)

        def send(method, suffix, body):
            return getattr(client, method)(url + suffix, json={'baseVersion': session['version'], **body})

        def operation(name, method, suffix, body, authorized, oracle):
            nonlocal session
            before = deepcopy(host.store.get(session['id']))
            started = perf_counter()
            response = send(method, suffix, body)
            elapsed = (perf_counter()-started)*1000
            if response.status_code != 200:
                raise AssertionError(name + ': ' + response.text)
            session = response.json()
            after = deepcopy(host.store.get(session['id']))
            record = host.store.version(session['id'], session['version'])
            legacy = compute_fidelity(before, after, record['kind'], record)
            ref = 'round:' + str(len(rows)+1)
            goals = [assertion(name, oracle(before, after), ref)]
            if name == '降低预算6000到5000':
                task_expectations['budgetCeiling'] = 5000
            if name == '锁定第一天':
                task_expectations['lockedDay'] = body['componentId']
            history = []
            for g in after.get('requirements', []):
                if g['status'] == 'active':
                    value = (after['tripState']['hotelId'] == original_hotel) if g['kind'] == 'keep_hotel' else None
                    history.append(assertion(g['id'], value, ref, 'fixture_history_oracle'))
            if 'budgetCeiling' in task_expectations:
                history.append(assertion('budget-at-most-5000',after['tripState']['budgetLimit'] <= task_expectations['budgetCeiling'],ref))
            if 'lockedDay' in task_expectations:
                history.extend([assertion('day1-lock-retained',task_expectations['lockedDay'] in after['persistedConstraints']['lockedComponentIds'],ref),
                                assertion('day1-snapshot-retained',after['tripState']['days']['day1'] == original_day,ref)])
            public_state = current()
            functions = [assertion('GET_saved_state', all(public_state.get(k) == after.get(k) for k in SNAPSHOT_KEYS if k in after), ref, 'executed_HTTP_API')]
            # The frozen task grants payload paths independently of server audit.
            authorization = {'directPaths': authorized, 'derivedValues': {}, 'source': 'frozen_task_authorization_v1'}
            if record['kind'] == 'restricted_patch':
                # Only exact replay-derived values can extend the task grant.
                authorization['derivedValues'] = legacy.get('verifiedAuthorization', {}).get('derivedValues', {})
            evidence = build_evidence(before, after, legacy, goal_checks=goals, history_checks=history,
                functional_checks=functions, authorization=authorization, latency_ms=round(elapsed, 3))
            failures = [k for k, v in evidence['metrics'].items() if v['status'] == 'failed']
            # Identity parent changes are reported, even when the move is legal.
            failures = [f for f in failures if f != 'componentIdentityRetention']
            rows.append({'round': len(rows)+1, 'action': name, 'kind': record['kind'],
                'beforeVersion': before['version'], 'afterVersion': after['version'],
                'before': payload_snapshot(before), 'after': payload_snapshot(after),
                'activeGoals': [g for g in after['requirements'] if g['status'] == 'active'], 'taskExpectations':deepcopy(task_expectations),
                'request': {'method': method, 'path': suffix, 'body': body},
                'serverAudit': {k: record.get(k) for k in ('allowedPaths', 'patch', 'selectedComponentIds', 'authorization')},
                'result': 'failed' if failures else 'passed', 'failureReasons': failures, 'evidence': evidence})
            checkpoint()
            assert not failures, (name, failures)
            assert after['tripState']['hotelId'] == original_hotel
            assert after['tripState']['days']['day1'] == original_day
            return record

        def goal(action='add', **body):
            return {'action': action, 'confirm': True, **body}

        operation('确认保留酒店', 'post', '/requirements', goal(text='保留酒店', kind='keep_hotel'), ['/requirements'],
                  lambda b,a: a['requirements'][-1]['expected'] == original_hotel)
        operation('降低预算6000到5000', 'patch', '/direct', {'kind': 'budget', 'value': 5000}, ['/tripState/budgetLimit'],
                  lambda b,a: a['tripState']['budgetLimit'] == 5000)
        day_lock = binding('day1', 'DayCard')['componentId']
        operation('锁定第一天', 'patch', '/editor/locks', {'componentId': day_lock, 'locked': True},
                  ['/persistedConstraints/lockedComponentIds'], lambda b,a: day_lock in a['persistedConstraints']['lockedComponentIds'])
        operation('确认轻松偏好', 'post', '/requirements', goal(text='轻松一点', kind='preference'), ['/requirements'],
                  lambda b,a: a['requirements'][-1]['text'] == '轻松一点')
        old_goal = session['requirements'][-1]['id']
        saved_version, saved_state = None, None
        for edit in range(10):
            if edit == 2:
                operation('明确替换旧偏好', 'post', '/requirements', goal('replace', requirementId=old_goal,
                    text='优先室内', kind='preference'), ['/requirements'],
                    lambda b,a: next(g for g in a['requirements'] if g['id'] == old_goal)['status'] == 'superseded')
            if edit == 3:
                replacement = session['requirements'][-1]['id']
                operation('停用新偏好并正确遗忘', 'post', '/requirements', goal('retire', requirementId=replacement), ['/requirements'],
                    lambda b,a: all(g['status'] != 'active' for g in a['requirements'] if g['id'] in (old_goal, replacement)))
            day = 'day3' if edit % 2 == 0 else 'day2'
            card = binding(day)
            field = 'description'
            value = f'固定任务第{edit+1}次指定卡片说明'
            if edit == 1:
                field = 'startTime'
                stop = next(s for s in session['tripState']['days'][day]['stops'] if s['id'] == card['stopId'])
                hour, minute = map(int, stop['startTime'].split(':'))
                value = f'{(hour*60+minute+10)//60:02d}:{(minute+10)%60:02d}'
            if edit == 4:
                field = 'placeId'
                occupied = {s['placeId'] for s in session['tripState']['days'][day]['stops']}
                value = min((p for p in session['catalog']['places'] if p['id'] not in occupied), key=lambda p:(p['cost'],p['id']))['id']
            path = '/entities/activities/' + card['entityId'] + '/' + field
            # First edit explicitly selects a period; later edits select cards.
            request = {'selectedComponentId': card['parentId'] if edit == 0 else card['componentId'], 'fields': [field],
                       'patch': [{'op': 'replace', 'path': path, 'value': value}]}
            before_preview = current()
            preview = send('post', '/editor/preview', request)
            assert preview.status_code == 200, preview.text
            assert current() == before_preview, 'Preview has side effects'
            index = next(i for i,s in enumerate(session['tripState']['days'][day]['stops']) if s['id'] == card['stopId'])
            payload_path = f'/tripState/days/{day}/stops/{index}/{field}'
            operation(f'局部编辑{edit+1}:{day}/{field}', 'post', '/editor/apply', {'previewId': preview.json()['previewId']},
                [payload_path], lambda b,a, d=day,i=index,f=field,v=value: a['tripState']['days'][d]['stops'][i].get(f) == v)
            if edit == 5:
                saved_version, saved_state = session['version'], payload_snapshot(host.store.get(session['id']))
                undo_target = deepcopy(rows[-1]['before'])
                operation('撤销第六次编辑', 'post', '/undo', {}, ['/'+k for k in SNAPSHOT_KEYS],
                          lambda b,a: payload_snapshot(a) == undo_target)
                operation('恢复第六次编辑快照', 'post', '/versions/restore', {'targetVersion': saved_version, 'confirmRestore': True},
                          ['/'+k for k in SNAPSHOT_KEYS], lambda b,a: payload_snapshot(a) == saved_state)

        def reject(name, method, suffix, body, expected):
            before = deepcopy(host.store.get(session['id']))
            before_count = len(host.store.versions(session['id']))
            start = perf_counter()
            response = send(method, suffix, body)
            after = deepcopy(host.store.get(session['id']))
            passed = response.status_code == expected and after == before and len(host.store.versions(session['id'])) == before_count
            negatives.append({'name': name, 'passed': passed, 'expectedHTTP': expected, 'actualHTTP': response.status_code,
                'response': response.json(), 'before': payload_snapshot(before), 'after': payload_snapshot(after),
                'authorization': body, 'latencyMs': round((perf_counter()-start)*1000, 3),
                'actualDiff': changed_leaf_paths(payload_snapshot(before), payload_snapshot(after)), 'snapshotUnchanged': after == before,
                'failureReason': None if passed else 'Unexpected status or persistent side effect'})
            checkpoint()
            assert passed, (name, response.text)

        card = binding('day3')
        base_request = {'selectedComponentId': card['componentId'], 'fields': ['description']}
        for name,path,op,val,status in [
            ('越权预算', '/budgetLimit','replace', 1,403),
            ('祖先整树替换','/entities','replace', {},403),
            ('组件身份破坏','/ui/components/'+card['componentId']+'/id','replace','bad',403),
            ('数组新增','/dayOrder/-','add','bad',400),
            ('非法Pointer逃逸','/entities/~2bad','replace','bad',400),
        ]:
            reject(name,'post','/editor/preview',{**base_request,'patch':[{'op':op,'path':path,'value':val}]},status)
        locked_card = binding('day1')
        reject('锁定日期修改','post','/editor/preview',{'selectedComponentId':locked_card['componentId'], 'fields':['description'],
            'patch':[{'op':'replace','path':'/entities/activities/'+locked_card['entityId']+'/description','value':'attack'}]},423)
        other_hotel = next(h['id'] for h in session['catalog']['hotels'] if h['id'] != original_hotel)
        reject('违反保留酒店','patch','/direct',{'kind':'hotel','value':other_hotel},422)
        reject('旧版本写入','patch','/direct',{'baseVersion':1,'kind':'budget','value':4000},409)
        reject('恢复缺少确认','post','/versions/restore',{'targetVersion':1,'confirmRestore':False},422)

        # Real candidate cache: cancel/discard has no DB effect; a second client
        # in the same visitor session invalidates the old candidate version.
        before_cancel = deepcopy(host.store.get(session['id']))
        batch = send('post','/edits/candidates',{'selectedComponentIds':[binding('day3','DayCard')['componentId']],
            'instruction':'安排轻松一些','agentMode':'mock','fields':['description','startTime']})
        assert batch.status_code == 200, batch.text
        candidates = batch.json()['candidates']
        assert host.store.get(session['id']) == before_cancel
        accepted = [{'strategy': c['strategy'], 'checked': validate_patch(before_cancel,
            [binding('day3','DayCard')['componentId']],c['patch'],['description','startTime'])} for c in candidates]
        shadow = deepcopy(candidates)
        report = rerank_results(shadow, accepted)
        assert [c['evaluation']['score'] for c in shadow] == [c['evaluation']['score'] for c in candidates]
        comparisons.append({'dataNature':'real_API_mock_candidates', 'legacy': [{'strategy':c['strategy'],'score':c['evaluation']['score']} for c in candidates],
                            'shadow': report, 'legacyScoresPreserved': True})
        second = stack.enter_context(TestClient(host.app))
        second.cookies.update(client.cookies)
        client = second
        operation('第二客户端降低预算到4900', 'patch', '/direct', {'kind':'budget','value':4900}, ['/tripState/budgetLimit'],
                  lambda b,a: a['tripState']['budgetLimit'] == 4900)
        reject('双客户端旧候选提交','post','/edits/commit',{'candidateId':candidates[0]['candidateId'],'baseVersion':candidates[0]['baseVersion']},409)
        persisted = deepcopy(host.store.get(session['id']))
        host.store = Store(Path(temporary))
        host.store.proposals.clear()
        assert host.store.get(session['id']) == persisted, 'Reopen persistence differs'
        assert current()['requirements'] == persisted['requirements']

        # Inject corruption ONLY in offline copies to validate detection power.
        before = persisted
        corrupt = deepcopy(before)
        corrupt['tripState']['days']['day1']['note'] = 'injected unauthorized note'
        corrupt['presentationSettings']['showBudgetDetails'] = not before['presentationSettings']['showBudgetDetails']
        fault = build_evidence(before,corrupt,{},authorization={'directPaths':[], 'source':'frozen_zero_grant'})
        assert fault['metrics']['unauthorizedChangeCount']['value'] == 2
        counterfactual = optimize_candidates([
            {'id':'failed-tiny-edit','eligible':True,'metrics':{'goalCompletion':0,'changeEconomy':1}},
            {'id':'completed-large-edit','eligible':True,'metrics':{'goalCompletion':1,'changeEconomy':0}}])
        assert counterfactual['ranked'][0]['id'] == 'completed-large-edit'
        return {'format':'verified-fidelity-run-v2',**provenance(),'fixture':True,'realModel':False,
            'fixtureInitialState':initial,'fixtureSHA256':hashlib.sha256(json.dumps(initial,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            'rounds':rows,'negativeCases':negatives,'injectedFault':{'dataNature':'offline_injected_corruption','evidence':fault},
            'rankingComparisons':comparisons,'goalFailureRankingProbe':counterfactual,
            'persistenceReopenPassed':True,'previewCancelNoSideEffects':True,
            'summary':{'rounds':len(rows),'scopedEdits':10,'passedRounds':sum(r['result']=='passed' for r in rows),
                       'negativePassed':sum(r['passed'] for r in negatives),'negativeTotal':len(negatives)}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('Output must not exist; retain previous evidence')
    args.out.mkdir(parents=True)
    def checkpoint(value):
        temporary = args.out/'progress.tmp'
        temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        temporary.replace(args.out/'progress.json')
    try:
        result = run(checkpoint)
    except Exception as error:
        import traceback
        (args.out/'failure.json').write_text(json.dumps({'formalExperiment':False,'error':str(error),
            'traceback':traceback.format_exc(),'partialEvidence':'progress.json'},ensure_ascii=False,indent=2),encoding='utf-8')
        raise
    (args.out/'evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    with (args.out/'rounds.csv').open('w',encoding='utf-8-sig',newline='') as file:
        keys = ['round','action','result','goalCompletionRate','activeGoalRetentionRate','unauthorizedChangeCount',
                'protectedStateRetentionRate','functionalRegressionRate','layoutNonTargetShift','verifiedGoals','activeGoals','latencyMs']
        writer = csv.DictWriter(file,fieldnames=keys)
        writer.writeheader()
        for row in result['rounds']:
            e = row['evidence']
            writer.writerow({**{k:row[k] for k in ('round','action','result')},
                **{k:e['metrics'][k]['value'] for k in keys if k in e['metrics']},
                **{k:e[k] for k in ('verifiedGoals','activeGoals','latencyMs')}})
    (args.out/'summary.json').write_text(json.dumps(result['summary'],indent=2)+'\n',encoding='utf-8')
    checkpoint({'status':'completed','formalExperiment':False,'evidenceFile':'evidence.json'})
    print(json.dumps(result['summary']))


if __name__ == '__main__':
    main()
