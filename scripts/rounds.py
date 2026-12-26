"""VIIIA. Review one depth against its evidence and the preceding depth."""
from collections import defaultdict, deque


def route(adj, start, targets):
    queue=deque([start])
    seen={start:None}
    while queue:
        s=queue.popleft()
        if s in targets:
            path=[]
            while seen[s]:
                s,k=seen[s]
                path.append(k)
            return path[::-1]
        for t,k in adj[s]:
            if t not in seen:
                seen[t]=(s,k)
                queue.append(t)
    return None


def relation(d, cuts):
    adj=defaultdict(list)
    for k in sorted(set(d['active'])-set(cuts)):
        e=d['model']['edges'][k]
        adj[e['src']].append((e['dst'],k))
    return adj


def signature(s, data):
    return 'must' if s in data['must'] else 'can_only' if s in data['can'] else 'no_path'


def view(d, data, cuts, paths):
    states=d['model']['states']
    adj=relation(d,cuts)
    goals={s for s,n in data['rank'].items() if n==0}
    must=set(data['must'])
    rows={}
    for s in d['reachable']:
        loops=[k for t,k in adj[s] if route(adj,t,{s}) is not None]
        rows[s]=dict(status=signature(s,data),rank=data['rank'].get(s),
                     exits={k:t for t,k in adj[s]},cycles=loops,owed=states[s]['owed'])
    owed={s for s in rows if states[s]['owed']}
    bad=owed-must
    out=dict(states=rows, outstanding=sorted(bad), all_must=not bad if owed else None)
    if bad:
        s=min(bad,key=lambda x:(len(paths[x]),x))
        v=s
        seen={}
        trail=[]
        while v not in seen:
            seen[v]=len(trail)
            pair=next(((t,k) for t,k in adj[v] if t not in must),None)
            if pair is None:
                break
            v,k=pair
            trail.append(k)
        out['example']=dict(start=s,prefix=paths[s],success=route(adj,s,goals),
            trail=trail,end=v,owed=states[v]['owed'],cycle_at=seen[v] if pair else None,
            reason='цикл' if pair else 'законная остановка' if states[v].get('terminal')=='stop' else 'тупик')
    return out


def accepted(case, spec):
    """Compatibility entry for old documents, using the shared condition language."""
    from pathlib import Path
    import runpy
    predicate=spec.get('goal_condition')
    if predicate is None:
        predicate=legacy_condition(case,spec)
    try:
        return runpy.run_path(str(Path(__file__).with_name('kernel.py')))['holds'](predicate,case)
    except (KeyError,ValueError,TypeError):
        return False


def legacy_condition(case,spec):
    if not spec.get('parts') or not case.get('version') or not case.get('receipt'):
        return False
    return ['all',['=','recipient',spec.get('recipient')],['=','access','recipient'],
            ['=','owed',[]],['=','delivery_versions',dict.fromkeys(spec['parts'],case['version'])]]


def feedback(before, after):
    fields=('owed','facts','information','available','exit_when')
    if any(k not in x for k in fields for x in (before,after)):
        return 'unknown'
    old,new=set(before['owed']),set(after['owed'])
    if new-old or set(before['facts'])-set(after['facts']):
        return 'regression'
    if old-new or set(after['facts'])-set(before['facts']):
        return 'partial' if new else 'settled'
    if any(before[k]!=after[k] for k in fields[2:]):
        return 'changed'
    return 'repeat'


def valid_ref(root,ref):
    try:
        file,a,b=ref.rsplit(':',2)
        p=(root/file).resolve()
        return (root in p.parents and not file.startswith('/') and p.is_file()
                and 1<=int(a)<=int(b)<=len(p.read_bytes().splitlines()))
    except (ValueError,TypeError,AttributeError):
        return False


def review(d, spec, parent, engine, root):
    m=d['model']
    nodes=m['states']
    edges=m['edges']
    region=set(d['reachable'])
    strict=relation(d,())
    paths=engine['walk'](m['starts'],strict)
    cuts=set(m.get('exclude_future',{}))
    plan=(spec or {}).get('round',{})
    todo=[]
    def gap(place,reason):
        todo.append(dict(at=place,reason=reason))
    modes={'strict':view(d,d,(),paths)}
    if cuts:
        modes['conditional']=view(d,d['suffix'],cuts,paths)
    result=dict(version='VIIIA',next=todo,modes=modes,returns={},restore={},changes={})
    if not plan:
        gap('цель','нужна независимая опись round в --baseline до переноса на код')
    else:
        yes,no=plan.get('success',{}),plan.get('near',{})
        if 'stops' not in plan:
            gap('остановки','задать явный перечень, включая пустой')
        required=set(yes)
        if (not accepted(yes,spec) or not no or not required<=no.keys() or accepted(no,spec)
                or not plan.get('difference')):
            gap('цель','проверьте минимальную пару успеха и ложной приёмки')
        if not plan.get('command') or not valid_ref(root,plan.get('source')) or not spec.get('recipient'):
            gap('вход','не установлены требование, команда или получатель')
        if set(plan.get('starts',[]))!=set(m['starts']):
            gap('вход','расходятся точки возникновения обязательства')
        if set(plan.get('stops',[]))!={s for s in region if nodes[s].get('terminal')=='stop'}:
            gap('остановки','сверьте законные завершения')
        for s,n in nodes.items():
            if s in region and d['rank'].get(s)==0 and not accepted(n,spec):
                gap(s,'приёмка расходится с внешней целью')
        expected=plan.get('outcomes',{})
        active={k for s in region for _,k in strict[s]}
        for k in sorted(active|expected.keys()):
            if k not in active or k not in expected:
                gap(k,'нет активного перехода' if k not in active else 'нет независимой ветви кода')
                continue
            row=expected[k]
            e=edges[k]
            if e.get('cases') is None or sorted(row.get('cases',[]))!=sorted(e.get('cases') or []):
                gap(k,'сверьте допустимые случаи')
            for f in ('src','dst','event','effect','actor','recipient','role'):
                if not row.get(f) or row[f]!=e.get(f):
                    gap(k,'сверьте '+f)
            if not row.get('ref') or row['ref'] not in e['refs']:
                gap(k,'нет привязки исхода')
            ref=row.get('accept_ref','')
            valid=valid_ref(root,ref)
            if not valid or ref not in e.get('accept_refs',[]) or e.get('handoff') is not True:
                gap(k,'проверьте применение получателем')
            if k in cuts and row.get('role')!='failure':
                gap(k,'возвращён законный исход или восстановление')
            if not row.get('atomic'):
                gap(k,row.get('remaining') or 'раскрыть следующую границу прерывания')
        for s in region:
            n=nodes[s]
            if n['owed'] and not n.get('wake'):
                gap(s,'кто подхватит запись после восстановления при пустой очереди')
        if not d.get('refinement'):
            gap('дерево','добавить refinement и проверить дочерние выходы')
    for problem in (d.get('refinement') or {}).get('gaps',[]):
        gap('дерево',problem)
    for s,record in modes['strict']['states'].items():
        for k in record['cycles']:
            target=edges[k]['dst']
            change=feedback(nodes[s],nodes[target])
            result['returns'][k]=dict(change=change,cycle=[k]+route(strict,target,{s}))
            if plan and change=='unknown':
                gap(k,'сравнить остаток, факты, информацию, действия и условие выхода')
    for k in sorted(cuts):
        allowed=cuts-{k}
        adj=relation(d,allowed)
        e=edges[k]
        back=route(adj,e['dst'],{e['src']})
        goals={s for s,n in d['rank'].items() if not n}
        can,must,_=engine['outcomes'](region,strict,goals,set(),allowed)
        result['restore'][k]=dict(lost=sorted(set(d['suffix']['must'])-must),
            added_can=sorted(can-set(d['suffix']['can'])),cycle=[k]+back if back is not None else None,
            parallel=any(t==e['dst'] and edge!=k for t,edge in adj[e['src']]))
        if e.get('role')!='failure' or not m['exclude_future'][k].get('reason'):
            gap(k,'обосновать внешнее условие, сохранить законный возврат')
    for name,group in d['suffix'].get('restore_classes',{}).items():
        adj=relation(d,cuts-set(group['edges']))
        cycles={}
        for k in group['edges']:
            e=edges[k]
            back=route(adj,e['dst'],{e['src']})
            if back is not None:
                cycles[k]=[k]+back
        result.setdefault('restore_classes',{})[name]=dict(cycles=cycles,lost=group['lost'])
    if parent:
        mapping=m.get('parent_state',{})
        parent_modes=parent.get('review',{}).get('modes',{})
        if not parent_modes:
            gap('родитель','пересчитать предыдущий уровень в VIIIA')
        for mode in sorted(parent_modes.keys() | modes.keys()):
            if not parent_modes:
                break
            old=parent_modes.get(mode,parent_modes['strict'])
            if (mode in parent_modes)!=(mode in modes):
                gap(mode,'изменились допущения расчёта')
            before=old['states']
            after=modes.get(mode,modes['strict'])['states']
            project={s:mapping.get(s,s) for s in after}
            changes={}
            for s in sorted(before.keys()-set(project.values())):
                gap(s,'нет дочернего состояния')
            for s,r in after.items():
                p=project[s]
                if p not in before:
                    gap(s,'указать parent_state')
                    continue
                prev=before[p]
                exits=sorted({project[t] for t in r['exits'].values() if project[t]!=p})
                prior=sorted(set(prev['exits'].values())-{p})
                before_keys=set(prev['exits'])
                after_keys=set(r['exits'])
                old_edges=parent['model']['edges']
                changed=[k for k in sorted(before_keys & after_keys)
                         if any(old_edges[k].get(f)!=edges[k].get(f) for f in
                                ('event','guard','cases','actor','effect','recipient','role','handoff'))
                         or prev['exits'][k]!=project[r['exits'][k]]]
                facts=[f for f in ('owner','rights','version','recipient','access','delivery_versions','wake','receipt')
                       if parent['model']['states'][p].get(f)!=nodes[s].get(f)]
                if (facts or changed or before_keys!=after_keys or exits!=prior or r['cycles']!=prev['cycles'] or r['status']!=prev['status']
                        or set(r['owed'])!=set(prev['owed'])):
                    changes[s]=dict(parent=p,before=prev,after=r,projected_exits=exits,changed=changed,fields=facts)
                    gap(s,mode+' · проверить изменение выхода, цикла, долга или гарантии')
            result['changes'][mode]=changes
    for key in ('unknown','issues','unsafe'):
        for detail in d[key]:
            gap(key,detail)
    for problem in (d.get('baseline') or {}).get('errors',[]):
        gap('опись',problem)
    for row in (d.get('preflight') or {}).get('followup',[]):
        if row.get('status') in ('incomplete','unreviewed','open'):
            gap(row.get('id','отбор'),'проверить фактического читателя и запуск')
    if not any(n.get('owed') for s,n in nodes.items() if s in region):
        gap('обязательство','не определена область действующего долга')
    if not d['rank']:
        gap('цель','нет подтверждённой вершины, проверьте критерий и реальную приёмку')
    for k,item in (d.get('baseline') or {}).get('mechanisms',{}).items():
        if item['status']!='traced':
            gap(k,' · '.join(item.get('errors',[])) or item['status'])
    if d.get('coverage_status')=='не установлено':
        gap('охват','сверить незакрытые позиции в разделе «Границы проверки»')
    if parent and parent.get('review'):
        previous=parent['review']['next']
        now={(x['at'],x['reason']) for x in todo}
        result['recheck']=[dict(x,persisting=(x['at'],x['reason']) in now) for x in previous]
    incomplete={x['at'] for x in todo}
    for mode in modes.values():
        for s,row in mode['states'].items():
            row['evidence']='не установлено' if todo else 'сверено по описи'
            row['open_here']=sorted(({s}|set(row['exits'])) & incomplete)
    result['status']='уточнить' if todo else 'сверено в заявленных границах'
    return result


def headline(d):
    r=d['review']
    lines=['## VIIIA · '+d['model']['title'], 'Цель · '+str(d['model']['goal'])]
    for name in ('strict','conditional'):
        if name in r['modes']:
            states=r['modes'][name]['states']
            r['modes'][name]['entry_status']={k:states[k]['status'] for k in d['model']['starts']}
    for name,mode in r['modes'].items():
        label='Строго' if name=='strict' else 'При допущениях'
        value={True:'неизбежен',False:'не гарантирован',None:'нет области действующего долга'}[mode['all_must']]
        lines.append(label+' · полный результат на графе '+value)
        lines.append('Входы · '+', '.join(k+' — '+{'can_only':'путь есть, гарантии нет','must':'неизбежно','no_path':'нет пути на графе'}[v] for k,v in mode['entry_status'].items()))
        if 'example' in mode:
            x=mode['example']
            way=x['success']
            if x['trail']:
                at=x['cycle_at'] if x['cycle_at'] is not None else -1
                edge=d['model']['edges'][x['trail'][at]]
                lines.append('Граница · '+edge['src']+' → '+edge['dst']+' · '+edge['label']+' · '+str(edge['refs']))
            lines.append('Из '+x['start']+(' есть путь · '+str(way) if way is not None else ' пути на графе нет'))
            lines.append('Вход '+str(x['prefix'])+' · '+x['start']+' → '+str(x['trail'])+' → '+x['end']+
                         ' · '+x['reason']+' · остаток '+str(x['owed']))
    lines.append('Соответствие коду · '+r['status']+'. Нужна смысловая проверка.')
    for k,probe in r['restore'].items():
        if probe['cycle'] or probe['lost']:
            lines.append('Возврат '+k+' · потеряли MUST '+str(probe['lost'])+' · цикл '+str(probe['cycle']))
    for name,probe in r.get('restore_classes',{}).items():
        if probe['cycles']:
            lines.append('Возврат класса '+name+' · циклы '+str(probe['cycles']))
    if r['next']:
        first=r['next'][0]
        lines.append('Следующий проход · '+first['at']+' · '+first['reason']+' · все позиции в next.json')
    return '\n\n'.join(lines)


if __name__=='__main__':
    import argparse
    from html import escape
    from pathlib import Path
    p=argparse.ArgumentParser(description='Гипотеза до первого раскрытия')
    p.add_argument('goal')
    p.add_argument('output',type=Path)
    opt=p.parse_args()
    with opt.output.open('x',encoding='utf8') as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" width="880" height="140" viewBox="0 0 880 140">'
                '<g fill="#f3f6f7" stroke="#607080"><rect x="10" y="12" width="260" height="64" rx="14"/>'
                '<rect x="600" y="12" width="270" height="64" rx="14"/>'
                '<path d="M270 44H596" stroke-dasharray="6 5"/><path d="M587 39L597 44L587 49"/></g>'
                '<g fill="#233849" font-family="sans-serif" font-size="16" text-anchor="middle">'
                '<text x="140" y="50">Обязательство принято</text><text x="735" y="50">Результат получен</text>'
                '<text x="434" y="33">Гипотеза · требуется раскрытие</text>'
                '<text x="440" y="115">'+escape(opt.goal)+'</text></g></svg>')
