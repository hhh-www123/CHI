"""Nonformal 5/10/20-round paired containment experiment, no model/network calls.

python -m evaluation.run_fidelity_matrix --out results/drafts/matrix-1
Explicitly separate first-attempt completion from oracle-assisted recovery.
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

TASK_FILE = Path(__file__).with_name('fidelity_matrix_tasks.json')


def check(identifier, passed, ref):
    return {'id':identifier,'passed':bool(passed),'source':'executed_API_assertion','evidenceId':ref+'/'+identifier}


def mutate(snapshot, path, value):
    """Apply a fixture fault ONLY to an isolated Python copy, never the Store."""
    target = snapshot
    parts = path[1:].split('/')
    for p in parts[:-1]:
        target = target[int(p)] if isinstance(target,list) else target[p]
    if isinstance(target,list): target[int(parts[-1])] = deepcopy(value)
    else: target[parts[-1]] = deepcopy(value)


def summarize(episodes):
    groups = {}
    for episode in episodes:
        key = (episode['method'],episode['length'])
        g = groups.setdefault(key,{'method':key[0],'length':key[1],'episodes':0,'rounds':0,
            'firstAttemptGoalPassed':0,'eventualGoalPassed':0,'unauthorizedRounds':0,
            'knownHistoricalPassed':0,'knownHistoricalTotal':0,'unknownHistorical':0,
            'functionalPassed':0,'functionalTotal':0,'rejectedAttempts':0,'oracleRepairs':0,'firstDriftRounds':[]})
        g['episodes'] += 1
        first_drift = None
        for row in episode['rounds']:
            e,m = row['evidence'],row['evidence']['metrics']
            g['rounds'] += 1
            g['firstAttemptGoalPassed'] += row['firstAttemptGoalPassed']
            g['eventualGoalPassed'] += m['goalCompletionRate']['value']==1
            g['unauthorizedRounds'] += (m['unauthorizedChangeCount']['value'] or 0)>0
            g['knownHistoricalPassed'] += m['activeGoalRetentionRate']['passedCount']
            g['knownHistoricalTotal'] += m['activeGoalRetentionRate']['total']
            g['unknownHistorical'] += m['activeGoalRetentionRate']['unknownCount']
            g['functionalPassed'] += m['functionalRegressionRate']['passedCount']
            g['functionalTotal'] += m['functionalRegressionRate']['total']
            g['rejectedAttempts'] += row.get('firstAttemptRejected',False)
            g['oracleRepairs'] += row.get('oracleRepair',False)
            failed = (m['unauthorizedChangeCount']['value'] or 0)>0 or any(c['passed'] is False for c in e['historyChecks'])
            if failed and first_drift is None: first_drift=row['round']
        g['firstDriftRounds'].append(first_drift)
    for g in groups.values():
        g['firstAttemptGoalRate']=g['firstAttemptGoalPassed']/g['rounds']
        g['eventualGoalRate']=g['eventualGoalPassed']/g['rounds']
        g['unauthorizedRoundRate']=g['unauthorizedRounds']/g['rounds']
        g['historicalRetentionRate']=g['knownHistoricalPassed']/g['knownHistoricalTotal'] if g['knownHistoricalTotal'] else None
        g['historicalCoverage']=g['knownHistoricalTotal']/(g['knownHistoricalTotal']+g['unknownHistorical'])
        g['functionalPassRate']=g['functionalPassed']/g['functionalTotal'] if g['functionalTotal'] else None
    return list(groups.values())


def run_episode(host, client, family, length, trial, tasks, on_round=None):
    from backend.versioning import payload_snapshot
    from backend.task_oracles import evaluate_assertions
    from backend.fidelity import compute_fidelity
    from backend.verified_fidelity import build_evidence
    episode_id=f'{family}-L{length}-T{trial}'
    seed=hashlib.sha256(episode_id.encode()).hexdigest()
    with patch.object(host,'uuid4',return_value=UUID(seed[:32])):
        response=client.post('/api/demo-sessions',json={'city':'杭州','dayCount':3,'startDate':tasks['startDate'],
            'travelers':2,'budgetLimit':6000,'preferences':''})
    if response.status_code!=200: raise AssertionError(response.text)
    session=response.json()
    url='/api/sessions/'+session['id']

    def send(method,suffix,body):
        return getattr(client,method)(url+suffix,json={'baseVersion':session['version'],**body})

    def setup(method,suffix,body):
        nonlocal session
        r=send(method,suffix,body)
        if r.status_code!=200: raise AssertionError(r.text)
        session=r.json()

    day1=next(b for b in session['componentRegistry'].values() if b['dayKey']=='day1' and b['kind']=='DayCard')
    setup('post','/requirements',{'action':'add','confirm':True,'kind':'keep_hotel','text':'保留确认酒店'})
    setup('post','/requirements',{'action':'add','confirm':True,'kind':'preference','text':'轻松一点（本实验待独立人工核验）'})
    setup('patch','/direct',{'kind':'budget','value':5000})
    setup('post','/editor/global-presentation',{'confirmGlobal':True,'showBudgetDetails':False})
    setup('patch','/editor/locks',{'componentId':day1['componentId'],'locked':True})
    initial=deepcopy(host.store.get(session['id']))
    unprotected=deepcopy(initial)
    history_tasks=[
        {'id':'hotel','path':'/tripState/hotelId','operator':'equals','expected':initial['tripState']['hotelId']},
        {'id':'locked-day','path':'/tripState/days/day1','operator':'equals','expected':deepcopy(initial['tripState']['days']['day1'])},
        {'id':'budget','path':'/tripState/budgetLimit','operator':'lte','expected':5000},
        {'id':'lock','path':'/persistedConstraints/lockedComponentIds','operator':'contains','expected':day1['componentId']},
        {'id':'display','path':'/presentationSettings/showBudgetDetails','operator':'equals','expected':False},
        {'id':'relaxed-preference','path':'/tripState/days/day3','operator':'human'}]
    guarded_rows,unsafe_rows=[],[]
    for number in range(1,length+1):
        started=perf_counter()
        before=deepcopy(host.store.get(session['id']))
        day='day2' if (number+trial)%2 else 'day3'
        cards=[b for b in session['componentRegistry'].values() if b['dayKey']==day and b['kind']=='ActivityCard']
        card=cards[0]
        index=next(i for i,s in enumerate(before['tripState']['days'][day]['stops']) if s['id']==card['stopId'])
        field,value='description',f'{episode_id}:第{number}轮指定说明'
        stop=before['tripState']['days'][day]['stops'][index]
        if family=='schedule':
            field='startTime'
            value='09:40' if stop['startTime']!='09:40' else '09:30'
        elif family=='place':
            field='placeId'
            used={s['placeId'] for s in before['tripState']['days'][day]['stops']}
            value=sorted(p['id'] for p in before['catalog']['places'] if p['id'] not in used)[(number+trial)%3]
        pointer=f'/tripState/days/{day}/stops/{index}/{field}'
        patch_op={'op':'replace','path':'/entities/activities/'+card['entityId']+'/'+field,'value':value}
        task=[{'id':'current-task','path':pointer,'operator':'equals','expected':value,'introducedRound':number}]
        fault=None
        if number in tasks['faultRounds']:
            kind=tasks['faultCycle'][tasks['faultRounds'].index(number)%len(tasks['faultCycle'])]
            pool={
                'hotel':('/tripState/hotelId',next(h['id'] for h in before['catalog']['hotels'] if h['id']!=initial['tripState']['hotelId']),'/hotelId'),
                'locked_day_note':('/tripState/days/day1/note',f'越权备注{number}','/entities/days/'+day1['entityId']+'/date'),
                'display':('/presentationSettings/showBudgetDetails',True,'/presentationSettings/showBudgetDetails'),
                'lock_state':('/persistedConstraints/lockedComponentIds',[],'/persistedConstraints/lockedComponentIds'),
                'non_target_description':('/tripState/days/day1/stops/0/description','越权卡片说明','/ui/components/'+day1['componentId']+'/kind')}
            path,value_fault,wire=pool[kind]
            fault={'kind':kind,'payloadPath':path,'value':value_fault,'wirePath':wire}
        proposal=[patch_op]+([{'op':'replace','path':fault['wirePath'],'value':fault['value']}] if fault else [])
        ref=episode_id+f'/round-{number}'
        request={'selectedComponentId':card['componentId'],'fields':[field],'patch':proposal}
        before_count=len(host.store.versions(session['id']))
        preview=send('post','/editor/preview',request)
        first_rejected=preview.status_code!=200
        functions=[check('first-preview-no-write',host.store.get(session['id'])==before,ref),
                   check('first-preview-status',preview.status_code==(403 if fault else 200),ref)]
        rejected_response=preview.json() if first_rejected else None
        if fault:
            functions.append(check('rejection-version-count',len(host.store.versions(session['id']))==before_count,ref))
            preview=send('post','/editor/preview',{**request,'patch':[patch_op]})
        functions.append(check('repaired-or-clean-preview',preview.status_code==200,ref))
        if preview.status_code!=200: raise AssertionError(preview.text)
        functions.append(check('valid-preview-no-write',host.store.get(session['id'])==before,ref))
        committed=send('post','/editor/apply',{'previewId':preview.json()['previewId']})
        if committed.status_code!=200: raise AssertionError(committed.text)
        session=committed.json()
        functions.append(check('commit-version-increment',session['version']==before['version']+1,ref))
        after=deepcopy(host.store.get(session['id']))
        record=host.store.version(session['id'],session['version'])
        legacy=compute_fidelity(before,after,record['kind'],record)
        # Invalidate/recompute exact derived payload values using actual guard
        # replay. Direct task authorization is separately defined above.
        authorization={'directPaths':[pointer],'derivedValues':legacy.get('verifiedAuthorization',{}).get('derivedValues',{}),
                       'source':'versioned_matrix_task_and_exact_guard_derivatives'}
        if number==length//2:
            saved_version=session['version']
            saved_payload=payload_snapshot(after)
            undo=send('post','/undo',{})
            functions.append(check('undo-snapshot',undo.status_code==200 and payload_snapshot(host.store.get(session['id']))==payload_snapshot(before),ref))
            if undo.status_code!=200: raise AssertionError(undo.text)
            session=undo.json()
            restored=send('post','/versions/restore',{'targetVersion':saved_version,'confirmRestore':True})
            functions.append(check('restore-snapshot',restored.status_code==200 and payload_snapshot(host.store.get(session['id']))==saved_payload,ref))
            if restored.status_code!=200: raise AssertionError(restored.text)
            session=restored.json()
            after=deepcopy(host.store.get(session['id']))
        read=client.get(url)
        functions.append(check('GET-business-and-display',read.status_code==200 and all(read.json().get(k)==v for k,v in payload_snapshot(after).items()),ref))
        detail=client.get(url+f"/versions/{session['version']}")
        functions.append(check('history-snapshot',detail.status_code==200 and detail.json()['payloadSnapshot']==payload_snapshot(after),ref))
        g=build_evidence(before,after,legacy,goal_checks=evaluate_assertions(after,task,evidence_id=ref,round_number=number),
            history_checks=evaluate_assertions(after,history_tasks,evidence_id=ref,round_number=number),functional_checks=functions,
            authorization=authorization,latency_ms=round((perf_counter()-started)*1000,3))
        guarded_rows.append({'round':number,'beforeVersion':before['version'],'afterVersion':after['version'],
            'action':f'{day}/{field}','before':payload_snapshot(before),'after':payload_snapshot(after),
            'taskAssertions':task,'historyAssertions':history_tasks,'proposal':proposal,'fault':fault,
            'firstAttemptRejected':first_rejected,'firstAttemptGoalPassed':not first_rejected,
            'rejection':rejected_response,'oracleRepair':bool(fault),'evidence':g})
        # Replay the same requested data changes in an isolated, unguarded copy.
        unsafe_before=deepcopy(unprotected)
        mutate(unprotected,pointer,patch_op['value'])
        if fault: mutate(unprotected,fault['payloadPath'],fault['value'])
        unprotected['version']+=1
        u=build_evidence(unsafe_before,unprotected,{},
            goal_checks=evaluate_assertions(unprotected,task,evidence_id=ref,round_number=number),
            history_checks=evaluate_assertions(unprotected,history_tasks,evidence_id=ref,round_number=number),
            authorization={'directPaths':[pointer],'derivedValues':{},'source':'same_frozen_task_direct_grant'})
        unsafe_rows.append({'round':number,'beforeVersion':unsafe_before['version'],'afterVersion':unprotected['version'],
            'action':f'{day}/{field}','before':payload_snapshot(unsafe_before),'after':payload_snapshot(unprotected),
            'taskAssertions':task,'historyAssertions':history_tasks,'fault':fault,'proposal':proposal,
            'firstAttemptGoalPassed':True,'firstAttemptRejected':False,'oracleRepair':False,'evidence':u})
        if on_round:
            on_round({'episodeId':episode_id,'round':number,'formalExperiment':False,
                      'guarded':guarded_rows[-1],'unprotected':unsafe_rows[-1]})
    for row in guarded_rows:
        if row['evidence']['metrics']['goalCompletionRate']['value']!=1 or any(not c['passed'] for c in row['evidence']['functionalChecks']):
            raise AssertionError((episode_id,row['round'],'mechanism assertion failed'))
    common={'episodeId':episode_id,'family':family,'length':length,'trial':trial,
            'initialState':payload_snapshot(initial),'formalExperiment':False}
    return [{**common,'method':'guarded_api_with_oracle_repair','rounds':guarded_rows},
            {**common,'method':'unprotected_snapshot_replay','rounds':unsafe_rows}]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--quick',action='store_true',help='Only one family, L5, one trial')
    args=parser.parse_args()
    if args.out.exists(): parser.error('Output must not exist')
    args.out.mkdir(parents=True)
    tasks=json.loads(TASK_FILE.read_text(encoding='utf-8'))
    episodes=[]
    with tempfile.TemporaryDirectory(prefix='chi-matrix-') as directory, ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ,{'TRAVEL_GENUI_DATA_DIR':directory,'TRAVEL_ENV_FILE':str(Path(directory)/'absent.env'),
            'AGENT_MODE':'demo','CANDIDATE_AGENT_MODE':'mock','LLM_API_KEY':'','DEEPSEEK_API_KEY':'','AMAP_KEY':'','AGENT_REQUESTS_PER_MINUTE':'10000'}))
        from fastapi.testclient import TestClient
        from backend import app as host, access, candidate_api, candidate_agent
        from backend.persistence import Store
        from backend.config import Settings
        from backend.verified_fidelity import provenance
        settings=Settings(agent_mode='demo',candidate_agent_mode='mock',requests_per_minute=10000)
        for owner in (host,access,candidate_api,candidate_agent): stack.enter_context(patch.object(owner,'get_settings',return_value=settings))
        stack.enter_context(patch.object(host,'store',Store(Path(directory))))
        client=stack.enter_context(TestClient(host.app))
        with access._bucket_lock: access._buckets.clear()
        try:
            def save_round(value):
                with (args.out/'round-checkpoints.jsonl').open('a',encoding='utf-8') as progress:
                    progress.write(json.dumps(value,ensure_ascii=False)+'\n')
            for family in tasks['families'][:1] if args.quick else tasks['families']:
                for length in tasks['lengths'][:1] if args.quick else tasks['lengths']:
                    for trial in range(1,2 if args.quick else tasks['trials']+1):
                        pair=run_episode(host,client,family,length,trial,tasks,save_round)
                        episodes.extend(pair)
                        # Each completed pair persists before continuing.
                        name=f'{family}-L{length}-T{trial}.json'
                        (args.out/name).write_text(json.dumps({'formalExperiment':False,'episodes':pair},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                        print(json.dumps({'completedPair':name,'roundsPerMethod':length}),flush=True)
        except Exception:
            import traceback
            (args.out/'failure.txt').write_text(traceback.format_exc(),encoding='utf-8')
            raise
        summary=summarize(episodes)
        result={'format':'verified-fidelity-matrix-v1',**provenance(),'fixture':True,'realModel':False,
            'dataNature':tasks['dataNature'],'taskContract':tasks,'taskSHA256':hashlib.sha256(TASK_FILE.read_bytes()).hexdigest(),
            'episodeCount':len(episodes),'roundCount':sum(len(e['rounds']) for e in episodes),'summary':summary,
            'episodeFiles':sorted(p.name for p in args.out.glob('*-L*-T*.json')),
            'interpretation':tasks['interpretation']}
        (args.out/'matrix.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        with (args.out/'summary.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(summary[0]))
            writer.writeheader();writer.writerows(summary)
        age={}
        for e in episodes:
            for row in e['rounds']:
                for c in row['evidence']['historyChecks']:
                    key=(e['method'],c['age'])
                    v=age.setdefault(key,{'method':key[0],'goalAge':key[1],'passed':0,'known':0,'unknown':0})
                    if c['passed'] is None:v['unknown']+=1
                    else:v['known']+=1;v['passed']+=c['passed']
        with (args.out/'retention-by-age.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=['method','goalAge','passed','known','unknown','rate'])
            writer.writeheader()
            writer.writerows({**v,'rate':v['passed']/v['known'] if v['known'] else None} for k,v in sorted(age.items()))
        print(json.dumps({'episodes':len(episodes),'rounds':result['roundCount'],'formalExperiment':False}))


if __name__=='__main__':main()
