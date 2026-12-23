"""Independent controls for a declared finite graph. Read data only."""
import json
from collections import defaultdict


def equal(left, right):
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def requirements(m, spec, cite):
    parts = spec.get('parts', {})
    recipient = spec.get('recipient')
    gaps = []
    if not parts or not recipient:
        gaps.append('Не определены результат и получатель')
    for part, rule in parts.items():
        if not rule.get('basis') or not rule.get('refs'):
            gaps.append('Нет первичного основания · '+part)
        for ref in rule.get('refs', []):
            cite(ref)
    selected = m.get('required_parts', [])
    extra = sorted(set(selected)-parts.keys())
    missing = sorted(parts.keys()-set(selected))
    if extra or missing or len(selected)!=len(set(selected)):
        gaps.append(f'Состав цели расходится · лишние {extra} · пропущены {missing}')
    if not spec.get('requirements_source'):
        gaps.append('Происхождение требований не установлено')
    return dict(parts=parts, recipient=recipient, extra=extra, missing=missing, errors=gaps,
                origin=spec.get('requirements_source'), mechanisms={}, claims=[])


def goals_for(m, declared, control):
    result = set()
    for s in declared:
        n = m['states'][s]
        version = n.get('version')
        versions = n.get('delivery_versions') or {}
        if (version and control['parts'] and control['recipient'] and not n['owed']
                and n.get('receipt') and set(n['done'])==set(m['stages'])
                and n.get('recipient')==control['recipient'] and n.get('access')=='recipient'
                and all(versions.get(k)==version for k in control['parts'])
                and all(n.get(field,versions).get(k)==version for field in
                        ('visible_versions','active_versions','target_versions') for k in control['parts'])):
            result.add(s)
    return result


def visibility(m, paths, adj):
    # A previous coherent edition may remain accessible during a new build.
    snapshots, mixed, gaps = {}, [], []
    for s in sorted(paths):
        n = m['states'][s]
        if 'visible_versions' not in n:
            continue
        visible = n['visible_versions']
        current = n.get('active_versions', {})
        target = n.get('target_versions', {})
        keys = set(visible) | set(current) | set(target) | set(m.get('required_parts', []))
        snapshots[s] = {k:dict(target=target.get(k,n.get('version')),active=current.get(k),
                               visible=visible.get(k)) for k in sorted(keys)}
        if any(not isinstance(v,str) or not v for v in visible.values()):
            gaps.append(s+' · не установлена видимая версия')
        elif len(set(visible.values()))>1:
            mixed.append(s)
        if any(not info['target'] for info in snapshots[s].values()):
            gaps.append(s+' · не установлена целевая версия')
        if set(visible)-current.keys():
            gaps.append(s+' · не указана действующая версия для '+str(sorted(set(visible)-current.keys())))
        for t,k in adj[s]:
            edge = m['edges'][k]
            following = m['states'][t].get('visible_versions',{})
            vanished = visible.keys()-following.keys()
            if vanished and not (edge.get('hide_basis') and vanished<=set(edge.get('hide',[]))):
                gaps.append(k+' · исчезли видимые части без основания '+str(sorted(vanished)))
    return dict(snapshots=snapshots, mixed=mixed, gaps=gaps)


def check_order(m, scenario, paths, active):
    s = scenario.get('start')
    if s not in paths or not scenario.get('steps'):
        return 'нет входа или шагов'
    for step in scenario['steps']:
        k = step.get('edge')
        e = m['edges'].get(k)
        if k not in active or e['src']!=s or not e.get('cases'):
            return 'нет перехода '+str(k)
        s=e['dst']
        state=m['states'][s]
        tests=step.get('state',{})
        if not tests or any(field not in state or not equal(state[field],value) for field,value in tests.items()):
            return 'не совпало состояние после '+k
    return None


def inspect_case(expected, traces, variants, edges, cite):
    problems = []
    key = expected.get('key')
    window = expected.get('window','entry')
    out = dict(status='unverified', key=key, window=window, errors=problems,
               expectation={field:expected.get(field) for field in
                            ('trigger','record','conditions','recipient','operation','absent','wake_refs')})
    if not isinstance(key,list) or len(key)!=3 or not all(isinstance(x,str) for x in key):
        problems.append('Нет ключа различимой ветви')
        return out
    if tuple(key) not in variants:
        problems.append('Нет проверенного входного примера')
    matches=traces.get((tuple(key),window),[])
    if len(matches)!=1:
        problems.append('Нет однозначной цепочки')
        return out
    trace=matches[0]
    out.update(state=trace['state'],prefix=trace['prefix'],owner=trace['owner'],wake=trace['wake'])
    for name in ('refs','wake_refs'):
        if not expected.get(name):
            problems.append('Нет свидетельства '+name)
        for ref in expected.get(name,[]):
            cite(ref)
    if not expected.get('basis') or not expected.get('recipient'):
        problems.append('Нет основания или адресата')
    trigger=expected.get('trigger')
    if not trigger or not any(all(k in edges[e] and equal(edges[e][k],v) for k,v in trigger.items())
                              for e in trace['branch']):
        problems.append('Не подтверждён конкретный вход')
    record=trace['inputs'].get('record')
    if not isinstance(record,dict) or not expected.get('record'):
        problems.append('Нет независимого снимка записи')
    else:
        for field,value in expected['record'].items():
            if field not in record or not equal(record[field],value):
                problems.append('Расходится сохранённое поле '+field)
        for field in expected.get('absent',[]):
            if field in record:
                problems.append('Поле присутствует · '+field)
    decisions=trace['inputs'].get('filters',[])
    if key[0]!='retries':
        conditions=expected.get('conditions',{})
        if (not conditions or sorted(conditions)!=sorted(f['id'] for f in decisions)
                or sorted(expected.get('filters',conditions))!=sorted(conditions)):
            problems.append('Состав фильтров расходится')
        for d in decisions:
            rule=conditions.get(d['id'],{})
            if rule.get('reader')!=d['reader'] or not equal(rule.get('when'),d['when']):
                problems.append('Расходится читатель или условие '+d['id'])
    if trace['independent_wake'] is not True or not trace['owner'] or not trace['wake']:
        problems.append('Нет подтверждения самостоятельного запуска')
    if trace['status']=='traced':
        accepted=False
        for action in trace['actions']:
            edge=edges[action['path'][-1]]
            if (action['accepted'] is True and edge.get('recipient')==action['recipient']==expected.get('recipient')
                    and edge.get('accept_refs') and edge.get('operation')==expected.get('operation')):
                for ref in edge['accept_refs']:
                    cite(ref)
                accepted=True
        if not accepted:
            problems.append('Не подтверждены вызов и приёмка у ожидаемого адресата')
    elif trace['status']!='blocked':
        problems.append('Продолжение не установлено')
    if not problems:
        out['status']=trace['status']
    return out


def reconcile(m, spec, control, plan, boundaries, paths, active, cite):
    traces=defaultdict(list)
    for t in (boundaries or {}).get('continuations',[]):
        traces[tuple(t['key']),t['window']].append(t)
    variants={tuple(v['key']) for v in (plan or {}).get('variants',[]) if v['status']=='matched'}
    covered=set()
    for name,expected in spec.get('mechanisms',{}).items():
        result=inspect_case(expected,traces,variants,m['edges'],cite)
        control['mechanisms'][name]=result
        if result['status']!='unverified':
            covered.add((tuple(result['key']),result['window']))
    control['uncovered_handlers']=[r['id'] for r in (plan or {}).get('followup',[]) if r['status']=='unreviewed']
    control['unmapped_cases']=[list(k)+[w] for k,w in sorted(traces.keys()-covered)]
    control['orders']={name:check_order(m,order,paths,active) for name,order in spec.get('orders',{}).items()}
    rows=m.get('boundaries',{}).get('artifacts',[])
    for fact,expected in spec.get('facts',{}).items():
        for ref in expected.get('refs',[]):
            cite(ref)
        for part in expected.get('outputs') or [None]:
            claim=dict(fact=fact,output=part,expected=expected.get('value'),status='unverified')
            control['claims'].append(claim)
            candidates=[r for r in rows if r.get('fact')==fact and r['id']==part]
            if (len(candidates)!=1 or not expected.get('refs') or not expected.get('version')
                    or 'value' not in expected or not part):
                continue
            row=candidates[0]
            s=row.get('start')
            if s not in paths or not row.get('path') or not row.get('refs') or 'observed' not in row:
                continue
            for k in row['path']:
                e=m['edges'].get(k,{})
                if k not in active or e['src']!=s or not e.get('cases'):
                    break
                s=e['dst']
            else:
                n=m['states'][s]
                claim.update(path=paths[row['start']]+row['path'],observed=row['observed'])
                if (e.get('handoff') is True and row.get('recipient')==control['recipient']
                        and row.get('version')==n.get('version')==expected['version']
                        and n.get('delivery_versions',{}).get(part)==expected['version']):
                    claim['status']='consistent' if equal(row['observed'],claim['expected']) else 'contradiction'
    if not control['claims']:
        control['errors'].append('Нет независимых фактов для проверки содержания')
    if not control['mechanisms']:
        control['errors'].append('Не перечислены механизмы')


def snapshot(m, source, plan, active, paths):
    # Keep names as evidence of scope, not as proof that a path ran.
    points=(source or {}).get('inventory',[]) if isinstance(source,dict) else (source or [])
    signature=defaultdict(set)
    for k in active:
        e=m['edges'][k]
        if e['src'] in paths:
            for field in ('mechanism','failure','operation'):
                if e.get(field):
                    signature[field].add(str(e[field]))
    files={p['ref'].rsplit(':',2)[0] for p in points}
    if isinstance(source,dict):
        files.update(source.get('files',[]))
    return dict(files=sorted(files),
                points=len(points),handlers=(plan or {}).get('handlers',0),
                states=len(paths),edges=len(active),variants=len((plan or {}).get('variants',[])),
                paths={k:sorted(v) for k,v in sorted(signature.items())})


def compare_scope(old,new):
    a=old.get('baseline') or {}
    b=new.get('baseline') or {}
    prior=a.get('mechanisms',{})
    current=b.get('mechanisms',{})
    lost=[k for k in sorted(prior) if prior[k]['status'] in ('blocked','traced')
          and current.get(k,{}).get('status') not in ('blocked','traced')]
    left=old.get('scope_index',{})
    right=new.get('scope_index',{})
    changes=dict(changed_controls=sorted(k for k in prior.keys() & current.keys()
                    if not equal(prior[k].get('expectation'),current[k].get('expectation'))),
        removed_mechanisms=sorted(prior.keys()-current.keys()),lost_evidence=lost,
        lost_orders=sorted(set(a.get('orders',{}))-set(b.get('orders',{}))),
        lost_claims=sorted([list(x) for x in
            {(r['fact'],r['output']) for r in a.get('claims',[]) if r['status']!='unverified'}-
            {(r['fact'],r['output']) for r in b.get('claims',[]) if r['status']!='unverified'}]),
        removed_files=sorted(set(left.get('files',[]))-set(right.get('files',[]))),
        reduced_scope={k:[left[k],right.get(k)] for k in ('points','handlers','variants','states','edges')
                       if left.get(k,0)>right.get(k,0)},
        changed_goal=any(a.get(k)!=b.get(k) for k in ('recipient','parts')))
    for kind,values in left.get('paths',{}).items():
        changes['removed_'+kind]=sorted(set(values)-set(right.get('paths',{}).get(kind,[])))
    for name in ('raw','boundaries'):
        def evidence(row):
            if name=='raw':
                return {tuple(r[:3]) for r in (row.get('preflight') or {}).get('dispositions',[])
                        if r[3] in ('blocked','traced')}
            return {(kind,r['id'],r.get('variant','')) for kind,group in row['model'].get('boundaries',{}).items()
                    for r in group}
        changes['dropped_'+name]=sorted(evidence(old)-evidence(new))
    return {k:v for k,v in changes.items() if v}


def conclude(result, lines):
    plan=result.get('preflight') or {}
    spec=result.get('baseline')
    suffix=result['suffix']
    alerts=[]
    if not spec:
        alerts.append('Независимая опись не задана')
    else:
        alerts.extend(spec['errors'])
        if spec['uncovered_handlers']:
            alerts.append('Вне разбора · '+str(len(spec['uncovered_handlers'])))
        if spec['unmapped_cases']:
            alerts.append('Без независимой сверки · '+str(spec['unmapped_cases']))
        for ident,row in spec['mechanisms'].items():
            if row['status']!='traced':
                alerts.append(ident+' · '+row['status']+' · '+' / '.join(row['errors']))
        for ident,error in spec['orders'].items():
            if error:
                alerts.append(ident+' · '+error)
        for claim in spec['claims']:
            if claim['status']!='consistent':
                alerts.append(str(claim))
    if result.get('losses'):
        alerts.append('Изменения охвата или цели · '+str(sorted(result['losses']))+' · см. analysis.json → losses')
    if suffix and any(suffix.get(k) for k in ('last_exit','protected','unclassified')):
        alerts.append('Проверьте исключения и последние выходы')
    if result.get('inventory') and any(result['inventory'][k] for k in ('mismatch','unmapped','unlinked','incomplete','gaps')):
        alerts.append('Есть несопоставленные действия или пробелы наблюдения')
    if not result['scope_index']['points']:
        alerts.append('Нет внешней синтаксической описи')
    if plan.get('gaps'):
        alerts.append('Пробелы плана и привязок · '+str(len(plan['gaps'])))
    if result['warning']:
        alerts.append('Есть замечания к графу, раскрытию или разметке')
    if spec or result.get('losses') or suffix.get('last_exit') or suffix.get('protected'):
        result['warning'] |= bool(alerts)
    result['coverage_status']='не установлено' if alerts else 'представленные проверки пройдены'
    summary=['## Границы проверки','Охват · '+result['coverage_status'],
             'Результаты CAN и MUST ниже относятся к графу. Независимость исходных требований и выполнение кода подтверждает аналитик.',
             'Сопоставление с ручной разметкой · '+str(sum(v['status']=='matched' for v in plan.get('variants',[])))+
             ' · обработчики без разбора · '+str(plan.get('summary',{}).get('unreviewed',0))]
    if spec:
        summary.extend('Утверждение · '+str(c) for c in spec['claims'] if c['status']=='consistent')
        summary.extend('Передача · '+name+' · '+str(r.get('prefix')) for name,r in spec['mechanisms'].items()
                       if r['status']=='traced')
    summary.extend(alerts)
    lines[1:1]=summary


def compare_runs(previous,current):
    """Also compare older files without intent IDs and runs split across models."""
    def collect(rows):
        index=defaultdict(set)
        for row in rows:
            model=row['model']
            reached=set(row['reachable'])
            for k in row['active']:
                edge=model['edges'][k]
                if edge['src'] not in reached:
                    continue
                if edge.get('mechanism'):
                    index['paths'].add(edge['mechanism'])
                else:
                    for ref in edge.get('refs',[]):
                        index['source_anchors'].add((ref,edge.get('event'),edge.get('operation','')))
            for group in model.get('required_cases',[]):
                for v in group.get('variants',[]):
                    index['variants'].add((group['kind'],group['id'],v))
            for stage in model.get('audit_plan',[]):
                index['plan'].add((stage['kind'],stage['id'],stage.get('variant','')))
            for name in (row.get('baseline') or {}).get('mechanisms',{}):
                index['mechanisms'].add(name)
            index['sources'].update(row.get('sha256',{}))
            index['handlers'].update(r[1] for r in (row.get('preflight') or {}).get('dispositions',[])
                                     if r[0]=='exceptions')
        return index
    a,b=collect(previous),collect(current)
    return {k:sorted(v-b[k],key=str) for k,v in a.items() if v-b[k]}
