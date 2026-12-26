"""VIIIB: standalone finite certificate checker. No imports from the search engine."""
import json
import hashlib
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(items):
    result=dict(items)
    require(len(items)==len(result),'duplicate key')
    return result


def read(path):
    return json.loads(Path(path).read_text(encoding='utf8'),object_pairs_hook=unique,
                      parse_constant=lambda x: require(False,x))


def seal(*inputs):
    return hashlib.sha256(json.dumps(inputs,sort_keys=True,allow_nan=False).encode()).hexdigest()


def holds(expr, facts):
    if type(expr) is bool:
        return expr
    op,*args=expr
    if op in ('all','any','not'):
        require(args and (op!='not' or len(args)==1),'arity')
        values=[holds(arg,facts) for arg in args]
        return not values[0] if op=='not' else (all(values) if op=='all' else any(values))
    field,value=args
    a=facts[field]
    b=facts[value['field']] if isinstance(value,dict) and set(value)=={'field'} else value
    if op=='in':
        require(isinstance(b,list),'membership')
        return any(type(a)==type(x) and a==x for x in b)
    if op=='=':
        return seal(a)==seal(b)
    require(type(a)==type(b) and type(a) in (str,int,float),'order')
    return {'<':a<b,'<=':a<=b,'>':a>b,'>=':a>=b}[op]


def domain(c,m):
    nodes=m['states']
    require(c['starts'] and set(c['starts'])<=nodes.keys() and c['claims'],'empty scope')
    require(all(e['src'] in nodes and e['dst'] in nodes for e in m['edges'].values()),'endpoint')
    for q,r in c['claims'].items():
        require(r['source'] and holds(r['goal'],r['yes']) and not holds(r['goal'],r['near']),q)
        require(set(r['yes'])==set(r['near']) and sum(seal(x)!=seal(r['near'][k])
                for k,x in r['yes'].items())==1,'change one condition')
        for example in r.get('equivalent',[]):
            require(holds(r['goal'],example),'irrelevant difference')
    require(all(type(s.get('actual'))==list and isinstance(s.get('facts'),dict) for s in nodes.values()),'state')
    cuts=c.get('exclude',{})
    for k,a in cuts.items():
        require(k in m['edges'] and all(a.get(f) for f in ('source','scope','violation','reason'))
                and m['edges'][k].get('external_failure') is True,'unsupported exclusion '+k)
    return cuts


def review(c,m,i,R):
    gaps=[]
    def gap(at,why):
        gaps.append([at,why])
    if not i.get('source') or set(i.get('starts',[]))!=set(c['starts']):
        gap('entry','сверить источник и входы')
    for s in sorted(R):
        n=m['states'][s]
        required={q for q,r in c['claims'].items() if holds(r['active'],n['facts'])}
        actual=set(n['actual'])
        if required!=actual:
            gap(s,dict(lost=sorted(required-actual),extra=sorted(actual-required)))
        evidence=i.get('states',{}).get(s,{})
        if not evidence.get('ref') or seal(evidence.get('facts'))!=seal(n['facts']) or evidence.get('actual')!=n['actual']:
            gap(s,'сверить факты и остаток')
        if not evidence.get('closed'):
            gap(s,evidence.get('unknown') or 'не подтверждена полнота выходов')
    for s in sorted(i.get('states',{}).keys()-R):
        gap(s,'подтвердить достижимость или основание исключения')
    for k in sorted(m['edges'].keys()|i.get('branches',{}).keys()):
        edge=m['edges'].get(k)
        branch=i.get('branches',{}).get(k)
        if not edge or not branch:
            gap(k,'отсутствует в графе' if not edge else 'нет независимой ветви')
            continue
        if not branch.get('ref') or any(seal(edge.get(x))!=seal(branch.get(x))
                for x in ('src','dst','effect','external_failure')) or not branch.get('effect'):
            gap(k,'уточнить переход и эффект')
        if not branch.get('atomic') or not branch.get('finite'):
            gap(k,branch.get('remaining') or 'раскрыть промежуточный исход или зависание')
        if k in c.get('exclude',{}) and branch.get('external_failure') is not True:
            gap(k,'нет независимого основания исключения')
    for q,r in c['claims'].items():
        if r.get('fairness'):
            gap(q,'справедливость требует отдельного доказательства')
    return gaps


def check(c,m,inventory,cert):
    cuts=domain(c,m)
    require(cert['binding']==seal(c,m,inventory),'inputs changed')
    E=m['edges']
    R=set(c['starts'])
    while True:
        more={e['dst'] for e in E.values() if e['src'] in R}-R
        if not more:
            break
        R.update(more)
    require(cert['review']==review(c,m,inventory,R),'coverage')
    require(set(cert['proofs'])==set(c['claims']),'claims')
    for q,r in c['claims'].items():
        def select(expr):
            return {s for s in R if holds(expr,m['states'][s]['facts'])}
        goals=select(r['goal'])
        stop=select(r.get('stop',False))
        active=select(r['active'])
        require(not stop & (active|goals),'ambiguous termination')
        modes=cert['proofs'][q]
        require(set(modes)==({'strict','conditional'} if cuts else {'strict'}),'modes')
        for mode,p in modes.items():
            omitted=cuts if mode=='conditional' else {}
            out={s:set() for s in R}
            for k,e in E.items():
                if e['src'] in R and k not in omitted:
                    out[e['src']].add(e['dst'])
            require(('violations' in p)==('keep' in r),'preservation claim')
            for name in ('can','must'):
                rank=p[name]
                require(rank.keys()<=R and all(type(i)==int and i>=0 for i in rank.values()),'rank domain')
                for s in R:
                    targets=out[s] if s not in stop else set()
                    child=[rank[t] for t in targets if t in rank]
                    val=None
                    if s in goals:
                        val=0
                    elif child and (name=='can' or len(child)==len(targets)):
                        val=1+(min(child) if name=='can' else max(child))
                    require(rank.get(s)==val,'bad '+name+' rank '+s)
            require(set(p['cases'])==active,'active obligations')
            for s,row in p['cases'].items():
                def trace(start,path,prior=False,avoid=False):
                    v=start
                    visited=[v]
                    for k in path:
                        require(k in E and E[k]['src']==v and (prior or (k not in omitted and v not in stop)),'broken trace')
                        v=E[k]['dst']
                        visited.append(v)
                    require(not avoid or not goals.intersection(visited),'goal in counterexample')
                    return visited
                require(row['entry'] in c['starts'] and trace(row['entry'],row['prefix'],True)[-1]==s,'prefix')
                require(('success' in row)==(s in p['can']) and ('failure' in row)==(s not in p['must']),'evidence')
                if 'success' in row:
                    require(trace(s,row['success'])[-1] in goals,'goal')
                if 'failure' in row:
                    path=trace(s,row['failure'],avoid=True)
                    v=path[-1]
                    require(v in path[:-1] or v in stop or not out[v],'unfinished witness')
            # Least forward closure of the retention interval, including past failures.
            if 'keep' in r:
                release=select(r.get('until',False))
                live=set(goals)-release
                while True:
                    more={e['dst'] for e in E.values() if e['src'] in live}-release-live
                    if not more:
                        break
                    live.update(more)
                require(set(p['violations'])==live-select(r['keep']),'retention')
                for dest,row in p['violations'].items():
                    v=row['goal']
                    require(v in goals-release,'retention origin')
                    for k in row['path']:
                        require(E[k]['src']==v and E[k]['dst'] not in release,'retention path')
                        v=E[k]['dst']
                    require(v==dest,'retention end')
    return True


if __name__=='__main__':
    import sys
    check(*(read(x) for x in sys.argv[1:]))
    print('OK · finite graph certificate')
