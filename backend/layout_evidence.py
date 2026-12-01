"""Same-condition non-target DOM geometry measurement, explicitly not CLS."""
import math


def measure_layout(before, after, *, target_ids=(), tolerance_px=1.0, evidence_id='layout'):
    result = {'value':None,'status':'unverified','source':'browser_DOM_bounding_rects',
              'evidenceId':evidence_id,'methodVersion':'non-target-geometry-v1','reason':'',
              'matched':0,'missingIds':[],'shiftedIds':[],'maxShiftPx':None,'tolerancePx':tolerance_px}
    if not before or not after:
        return {**result,'reason':'缺少前后 DOM 测量'}
    if any(not isinstance(s.get('scroll'),dict) or not isinstance(s.get('browser'),str) or not s['browser'] for s in (before,after)):
        return {**result,'reason':'缺少浏览器版本或滚动条件证据'}
    if type(tolerance_px) not in (int,float) or not math.isfinite(tolerance_px) or tolerance_px<0:
        raise ValueError('Tolerance must be a finite nonnegative pixel count')
    if before.get('viewport') != after.get('viewport') or before.get('scroll') != after.get('scroll') or before.get('browser') != after.get('browser'):
        return {**result,'reason':'视口、浏览器版本或滚动条件不一致'}
    viewport = before.get('viewport',{})
    if any(type(viewport.get(k)) not in (int,float) or not math.isfinite(viewport[k]) or viewport[k]<=0 for k in ('width','height')):
        raise ValueError('Invalid viewport')
    a,b = before.get('rects',{}),after.get('rects',{})
    ids = (a.keys() | b.keys())-set(target_ids)
    missing = sorted(ids-(a.keys() & b.keys()))
    if not ids:
        return {**result,'status':'not_applicable','reason':'没有非目标组件'}
    shifts = {}
    for cid in sorted(ids-set(missing)):
        for rect in (a[cid],b[cid]):
            if any(type(rect.get(k)) not in (int,float) or not math.isfinite(rect[k]) for k in ('x','y','width','height')) or rect['width']<0 or rect['height']<0:
                raise ValueError('Invalid DOM rectangle')
        shifts[cid] = max(abs(a[cid][k]-b[cid][k]) for k in ('x','y','width','height'))
    if missing:
        return {**result,'status':'failed','reason':'非目标组件身份缺失；数值位移不能完整计算',
                'missingIds':missing,'matched':len(shifts),'shiftedIds':[k for k,v in shifts.items() if v>tolerance_px],
                'maxShiftPx':max(shifts.values(),default=None)}
    diagonal = math.hypot(viewport['width'],viewport['height'])
    maximum = max(shifts.values(),default=0)
    return {**result,'value':sum(shifts.values())/len(shifts)/diagonal,
            'status':'failed' if maximum>tolerance_px else 'passed','reason':'同条件 CSS 像素矩形差异；不是 CLS，位移不自动等于业务越权',
            'matched':len(shifts),'shiftedIds':[k for k,v in shifts.items() if v>tolerance_px],
            'maxShiftPx':maximum,'perComponentShiftPx':shifts}
