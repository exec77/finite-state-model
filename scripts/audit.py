"""VIIIB. One joint transition relation. Search is separate from checking."""
import json
import re
import runpy
from collections import defaultdict,deque
from pathlib import Path

here=Path(__file__).resolve().parent
K=runpy.run_path(str(here/'kernel.py'))
B=runpy.run_path(str(here/'build.py'))
holds=K['holds']


def reach(starts,adj,blocked=()):
    paths={s:(s,[]) for s in sorted(starts) if s not in blocked}
    queue=deque(paths)
    while queue:
        s=queue.popleft()
        origin,path=paths[s]
        for t,k in adj[s]:
            if t not in paths and t not in blocked:
                paths[t]=origin,path+[k]
                queue.append(t)
    return paths


def fail(start,adj,must):
    queue=deque([(start,[],{start})])
    seen=set()
    while queue:
        s,path,ancestors=queue.popleft()
        if not adj[s]:
            return path
        for t,k in adj[s]:
            if t in ancestors:
                return path+[k]
            if t not in must and t not in seen:
                queue.append((t,path+[k],ancestors|{t}))
                seen.add(t)
    # Converging BFS paths can mask a back edge.
    v=start
    path=[]
    seen=set()
    while v not in seen:
        seen.add(v)
        v,k=next((t,k) for t,k in adj[v] if t not in must)
        path.append(k)
    return path


def generate(c,m,i):
    cuts=K['domain'](c,m)
    E=m['edges']
    full=defaultdict(list)
    for k,e in E.items():
        full[e['src']].append((e['dst'],k))
    paths=reach(c['starts'],full)
    R=set(paths)
    proof={}
    for q,r in c['claims'].items():
        def select(expr):
            return {s for s in R if holds(expr,m['states'][s]['facts'])}
        goals=select(r['goal'])
        stop=select(r.get('stop',False))
        proof[q]={}
        for mode in (['strict','conditional'] if cuts else ['strict']):
            adj,back=defaultdict(list),defaultdict(list)
            for s in R-stop:
                for t,k in full[s]:
                    if mode=='strict' or k not in cuts:
                        adj[s].append((t,k))
                        back[t].append((s,k))
            _,must,_=B['outcomes'](R,adj,goals,stop)
            routes=reach(goals,back)
            data=dict(can={s:len(p) for s,(_,p) in routes.items()},
                      must=B['ranks'](adj,goals,must),cases={})
            for s in sorted(select(r['active']),key=lambda x:(len(paths[x][1]),x)):
                origin,prefix=paths[s]
                row=dict(entry=origin,prefix=prefix)
                if s in routes:
                    row['success']=routes[s][1][::-1]
                if s not in must:
                    row['failure']=fail(s,adj,must)
                data['cases'][s]=row
            if 'keep' in r:
                live=reach(goals,full,select(r.get('until',False)))
                data['violations']={s:dict(goal=g,path=p) for s,(g,p) in live.items() if s not in select(r['keep'])}
            proof[q][mode]=data
    return dict(binding=K['seal'](c,m,i),proofs=proof,review=K['review'](c,m,i,R))


def compare(parent,m,cert):
    old=parent['graph']
    mapping=m.get('parent_state',{})
    links=set()
    delta=[]
    internal=defaultdict(list)
    def project(s):
        return mapping.get(s,s)
    for k,e in m['edges'].items():
        a,b=project(e['src']),project(e['dst'])
        key=e.get('parent',k)
        if e.get('internal') and a==b and e.get('basis'):
            internal[e['src']].append((e['dst'],k))
        elif key in old['edges'] and [a,b]==[old['edges'][key][x] for x in ('src','dst')]:
            links.add(key)
            if old['edges'][key].get('effect')!=e.get('effect'):
                delta.append([k,'effect'])
        else:
            delta.append([k,'new or unmatched'])
    for s in old['states'].keys()-{project(x) for x in m['states']}:
        delta.append([s,'missing state'])
    if {project(x) for x in m['states'] if not any(e['src']==x for e in m['edges'].values())}!={
            x for x in old['states'] if not any(e['src']==x for e in old['edges'].values())}:
        delta.append(['deadlocks','changed'])
    for k in old['edges'].keys()-links:
        delta.append([k,'missing'])
    for s in m['states']:
        if any(s in reach([t],internal) for t,_ in internal[s]):
            delta.append([s,'internal cycle'])
        p=project(s)
        if p not in old['states']:
            delta.append([s,'no parent'])
        for q,modes in cert['proofs'].items():
            for mode,data in modes.items():
                prev=parent['certificate']['proofs'].get(q,{}).get(mode)
                if prev is None or any((s in data[x])!=(p in prev[x]) for x in ('cases','can','must')):
                    delta.append([s,q,mode,'changed'])
    return delta


def render(c,m,cert,out):
    dlist,svgs=[],[]
    for q,modes in cert['proofs'].items():
        d=modes['strict']
        s=next((s for s,x in d['cases'].items() if 'failure' in x),next(iter(d['cases']),None))
        if s is None:
            continue
        row=d['cases'][s]
        frames=[row['entry']]
        demo=row['prefix']+row.get('failure',row.get('success',[]))
        for k in demo:
            frames.append(m['edges'][k]['dst'])
        edges={k:dict(e,label=e.get('label',k),effect=e.get('effect',k)) for k,e in m['edges'].items()}
        states={}
        for key,n in m['states'].items():
            done=d['must'].get(key)==0
            name=n.get('label',key)
            states[key]=dict(actions=[name],done=[q] if done else [],stage='' if done else q,
                tip=n.get('tip',[q,name,str(n['facts']),str(n['actual']),c['claims'][q]['source']]))
        model=dict(title=q,scope=c['claims'][q]['source'],states=states,edges=edges,demo=demo,stages=[q])
        view=dict(model=model,frames=frames,active=list(edges),must=list(d['must']),
                  warning=bool(cert['review']),note='Срыв на графе' if 'failure' in row else 'Цель')
        dlist.append(view)
        svgs.append([B['svg'](view),B['svg'](view,True)])
        (out/f'map-{len(dlist)}.svg').write_text(svgs[-1][0])
    if dlist:
        page=(here.parent/'assets/view.html').read_text()
        (out/'index.html').write_text(page.replace('/*DATA*/',json.dumps([dlist,svgs]).replace('<',r'\u003c')))


def main():
    import argparse
    parser=argparse.ArgumentParser()
    for name in ('claim','graph','inventory','output'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--parent',type=Path)
    opt=parser.parse_args()
    c,m,i=map(K['read'],(opt.claim,opt.graph,opt.inventory))
    K['require'](all(re.fullmatch('[A-Za-z][A-Za-z0-9_]*',k) for k in [*m['states'],*m['edges']]),'ID')
    cert=generate(c,m,i)
    K['check'](c,m,i,cert)
    delta=[]
    if opt.parent:
        previous=K['read'](opt.parent/'round.json')
        K['check'](previous['claim'],previous['graph'],previous['inventory'],previous['certificate'])
        if previous['claim']!=c:
            delta.append(['claim','changed'])
        delta+=compare(previous,m,cert)
    tasks=cert['review']+delta
    if opt.parent:
        for q,old_modes in previous['certificate']['proofs'].items():
            for mode in old_modes:
                if mode not in cert['proofs'].get(q,{}):
                    tasks.append([q,mode,'removed claim or assumptions'])
        for s,n in m['states'].items():
            old=previous['graph']['states'].get(m.get('parent_state',{}).get(s,s))
            if old and (old['facts']!=n['facts'] or set(old['actual'])!=set(n['actual'])):
                tasks.append([s,'changed facts or obligations'])
    probes={}
    for k in c.get('exclude',{}):
        trial=dict(c,exclude={e:a for e,a in c['exclude'].items() if e!=k})
        candidate=generate(trial,m,i)
        K['check'](trial,m,i,candidate)
        probes[k]={}
        for q,modes in candidate['proofs'].items():
            data=modes.get('conditional',modes['strict'])
            base=cert['proofs'][q]['conditional']
            e=m['edges'][k]
            adj=defaultdict(list)
            for name,b in m['edges'].items():
                if name not in trial['exclude']:
                    adj[b['src']].append((b['dst'],name))
            back=reach([e['dst']],adj)
            probes[k][q]=dict(lost_must=sorted(base['must'].keys()-data['must'].keys()),
                new_can=sorted(data['can'].keys()-base['can'].keys()),
                cycle=[k]+back[e['src']][1] if e['src'] in back else None)

    cycles={}
    for q,r in c['claims'].items():
        for label in cert['proofs'][q]:
            adj=defaultdict(list)
            for k,e in m['edges'].items():
                if label=='conditional' and k in c.get('exclude',{}):
                    continue
                adj[e['src']].append((e['dst'],k))
            found={}
            for s in m['states']:
                for t,k in adj[s]:
                    back=reach([t],adj)
                    if s in back:
                        path=[k]+back[s][1]
                        loop=[m['edges'][x]['src'] for x in path]
                        found[k]=dict(path=path,states=loop,changed=sorted({
                            f for v in loop for f in m['states'][v]['facts']
                            if m['states'][v]['facts'][f]!=m['states'][s]['facts'].get(f)}))
            cycles[q,label]=found
    summary={q:{mode:cycles[q,mode] for mode in cert['proofs'][q]} for q in c['claims']}
    if opt.parent:
        for q,groups in summary.items():
            for mode,new in groups.items():
                previous_cycles=previous.get('cycles',{}).get(q,{}).get(mode,{})
                for k in set(new)|set(previous_cycles):
                    if new.get(k)!=previous_cycles.get(k):
                        tasks.append([k,q,mode,'cycle changed'])
    out=opt.output
    out.mkdir(parents=True)
    def save(name,obj):
        (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    save('certificate.json',cert)
    save('round.json',dict(claim=c,graph=m,inventory=i,certificate=cert,cycles=summary))
    save('sensitivity.json',probes)
    save('next.json',tasks)
    if opt.parent:
        earlier=K['read'](opt.parent/'next.json')
        save('followup.json',dict(persisting=[x for x in tasks if x in earlier],
             new=[x for x in tasks if x not in earlier],verify_resolution=[x for x in earlier if x not in tasks]))
    lines=['# VIIIB · проверенный конечный граф']
    for q,modes in cert['proofs'].items():
        for label,p in modes.items():
            cases=p['cases']
            def verdict(field):
                return 'не установлено' if not cases else 'опровергнуто' if field else 'доказано на графе'
            bad=cases.keys()-p['must'].keys()
            lines+=[f'## {q} · {label}', 'Действующих состояний · '+str(len(cases)),
                    'Есть продолжение из области долга · '+('да' if any(e['src'] in cases and
                    (label=='strict' or k not in c.get('exclude',{})) for k,e in m['edges'].items()) else 'нет'), 'Достижимость — '+verdict(cases.keys()-p['can'].keys()),
                    'Неизбежность — '+verdict(bad)]
            if not cases:
                lines.append('Пустая область не даёт гарантии.')
            if c['claims'][q].get('fairness'):
                lines.append('При условии справедливости — не установлено. Числа относятся к графу без справедливости.')
            if 'violations' in p:
                reached=any('success' in x for x in cases.values())
                lines.append('Сохранность на полном интервале — '+(verdict(p['violations']) if reached or p['violations'] else 'не установлено'))
                if p['violations']:
                    lines.append(str(next(iter(p['violations'].items()))))
            if bad:
                s=min(bad,key=lambda s:(len(cases[s]['prefix'])+len(cases[s]['failure']),s))
                lines.append('Состояние '+s+' · '+str(cases[s]))
                path=cases[s]['failure']
                end=m['edges'][path[-1]]['dst'] if path else s
                states=[s]+[m['edges'][k]['dst'] for k in path]
                if end in states[:-1]:
                    at=states.index(end)
                    lines.append('Цикл · '+str(path[at:])+' · проверьте повторяемость и вытеснение')
                elif holds(c['claims'][q].get('stop',False),m['states'][end]['facts']):
                    lines.append('Законная остановка · '+end)
                elif not i.get('states',{}).get(end,{}).get('closed'):
                    lines.append('Продолжение не установлено · '+end+' · проверить неизвестный выход')
                else:
                    lines.append('Тупик на графе · '+end)
            if label=='conditional':
                lines.append('Исключены только будущие переходы · '+str(c['exclude']))
    for k,probe in probes.items():
        lines.append('Возврат '+k+' · '+str(probe))
    lines+=['Соответствие реализации — не установлено автоматически. Свидетельства относятся к предъявленному графу.',
            'Следующее раскрытие · '+str(tasks[:5]) if tasks else 'Формальная сверка пройдена. Проверьте происхождение и реализуемость путей.']
    (out/'report.md').write_text('\n\n'.join(lines))
    render(c,m,cert,out)
    print(*lines,sep='\n')


if __name__=='__main__':
    main()
