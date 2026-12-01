"""Read-only, bounded task assertions, independent of patch/requirement guards.

These oracles prove explicit structured contracts, never open-ended preference
semantics or real travel prices. No expressions, code or model judges execute.
"""
import math
import re

MISSING = object()
VERSION = 'structured-task-oracle-v1'


def read_pointer(document, pointer):
    if not isinstance(pointer, str) or not pointer.startswith('/') or re.search(r'~(?![01])', pointer):
        raise ValueError('Expected an escaped nonroot JSON Pointer')
    value = document
    for raw in pointer[1:].split('/'):
        key = raw.replace('~1','/').replace('~0','~')
        if isinstance(value, dict):
            value = value.get(key, MISSING)
        elif isinstance(value, list) and re.fullmatch(r'0|[1-9][0-9]*', key):
            index = int(key)
            value = value[index] if index < len(value) else MISSING
        else:
            return MISSING
        if value is MISSING:
            return MISSING
    return value


def strict_equal(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(strict_equal(left[k],right[k]) for k in left)
    if isinstance(left, list):
        return len(left)==len(right) and all(strict_equal(a,b) for a,b in zip(left,right))
    return left == right


def evaluate_assertions(snapshot, assertions, *, evidence_id, round_number=None):
    if not isinstance(assertions, list) or len(assertions)>100:
        raise ValueError('Assertions must be a bounded list')
    results, ids = [], set()
    for item in assertions:
        identifier = item['id']
        if not isinstance(identifier,str) or not identifier or identifier in ids:
            raise ValueError('Assertion IDs must be unique strings')
        ids.add(identifier)
        introduced = item.get('introducedRound',0)
        ended = item.get('endedRound')
        if round_number is not None and (round_number < introduced or (ended is not None and round_number >= ended)):
            continue
        operator = item['operator']
        actual = read_pointer(snapshot,item['path'])
        expected = item.get('expected')
        passed, reason = None, ''
        if operator == 'human':
            reason = '开放语义缺少独立人工标签'
        elif operator == 'equals':
            passed = actual is not MISSING and strict_equal(actual,expected)
        elif operator == 'absent':
            passed = actual is MISSING
        elif operator in ('lte','gte'):
            numbers = all(type(v) in (int,float) and math.isfinite(v) for v in (actual,expected))
            if not numbers:
                raise ValueError('Numeric assertions require finite numbers, not bool')
            passed = actual <= expected if operator=='lte' else actual >= expected
        elif operator == 'contains':
            if not isinstance(actual,(str,list,dict)):
                passed = False
            else:
                passed = expected in actual
        else:
            raise ValueError('Unsupported assertion operator')
        results.append({'id':identifier, 'passed':passed, 'path':item['path'], 'operator':operator,
            'expected':expected, 'actual':None if actual is MISSING else actual,'actualExists':actual is not MISSING,
            'source':VERSION,'evidenceId':evidence_id+'/'+identifier,'reason':reason,
            'introducedRound':introduced,'age':round_number-introduced if round_number is not None else None})
    return results


def estimated_cost(snapshot):
    """Independent arithmetic over persisted catalog prices; not actual spend."""
    trip, catalog = snapshot['tripState'], snapshot['catalog']
    people = trip.get('travelers',1)
    rooms = trip.get('roomCount',(people+1)//2)
    prices = {p['id']:p['cost']+p['transportCost'] for p in catalog['places']}
    hotels = {h['id']:h['nightlyPrice'] for h in catalog['hotels']}
    values = [prices[s['placeId']]*people for d in trip['days'].values() for s in d['stops']]
    values += [hotels[trip['hotelId']]*trip['nights']*rooms,
               catalog.get('pricing',{}).get('foodPerPersonDay',180)*len(trip['days'])*people]
    if not all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in values):
        raise ValueError('Invalid persisted planning prices')
    return sum(values)


def component_snapshot(snapshot, binding, registry):
    """Reconstruct only documented data fields from raw stops, not projection."""
    day = snapshot['tripState']['days'][binding['dayKey']]
    if binding['kind']=='DayCard':
        return day
    if binding['kind']=='PeriodGroup':
        return {b['entityId']:component_snapshot(snapshot,b,registry) for b in registry.values()
                if b['kind']=='ActivityCard' and b.get('parentId')==binding['componentId']}
    stop = next(s for s in day['stops'] if s['id']==binding['stopId'])
    place = next(p for p in snapshot['catalog']['places'] if p['id']==stop['placeId'])
    return {'id':binding['entityId'],'dayId':registry[binding['parentId']]['entityId'],
            'period':snapshot['editorMetadata']['activityPeriods'][binding['entityId']],
            'title':place['name'],'placeId':stop['placeId'],'startTime':stop['startTime'],
            'description':stop.get('description',place.get('description',''))}
