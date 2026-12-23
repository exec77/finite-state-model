"""Prepare source evidence independently of the model, then reconcile leaf outcomes."""
import ast
import hashlib
import json
from pathlib import Path
from collections import defaultdict


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Повтор ключа '+key)
        result[key] = value
    return result


def read(path):
    return json.loads(Path(path).read_text(encoding='utf8'), object_pairs_hook=unique)


def tables(path, names):
    """Literal Python tables only. Do not import, evaluate or execute source."""
    tree = ast.parse(path.read_bytes())
    for name in names:
        bindings = [n.value for n in tree.body if isinstance(n, ast.Assign)
                    and len(n.targets)==1 and isinstance(n.targets[0], ast.Name)
                    and n.targets[0].id==name]
        if len(bindings)!=1 or not isinstance(bindings[0], ast.Dict):
            raise ValueError('Не установлено · требуется одно объявление словаря '+name)
        pairs = []
        for key, value in zip(bindings[0].keys, bindings[0].values):
            if not isinstance(key, ast.Tuple) or len(key.elts)!=3 or not all(
                    isinstance(n,ast.Constant) and isinstance(n.value,str) and n.value.strip()
                    for n in [*key.elts,value]):
                raise ValueError('Не установлено · динамическое правило '+name)
            pairs.append((tuple(n.value for n in key.elts),value.value))
        yield unique(pairs)


def collect(spec, root):
    """Bind the plan to distinct primary and implementation evidence."""
    hashes, gaps = {}, []
    cache = {}

    def source(name):
        p = (root/name).resolve()
        if Path(name).is_absolute() or root not in p.parents or not p.is_file():
            raise ValueError('Файл за пределами описи '+name)
        if name not in cache:
            raw = p.read_bytes()
            hashes[name] = hashlib.sha256(raw).hexdigest()
            cache[name] = raw.decode('utf8').splitlines()
        return cache[name]

    def cite(ref):
        name, first, last = ref.rsplit(':',2)
        lines = source(name)
        if not 1 <= int(first) <= int(last) <= len(lines):
            raise ValueError('Неверная ссылка '+ref)
        return '\n'.join(lines[int(first)-1:int(last)])

    for label, item in spec.items():
        def gap(msg):
            gaps.append(label+' · '+msg)
        if item.get('remaining'):
            gap('неразобранные границы '+str(item['remaining']))
        if item.get('origin')!='source' or any(k in item for k in ('edges','states','model','refinement')):
            gap('требуется независимый разбор до графа')
        for field in ('starts','recipient','parts','ledger','branches','positive','scope'):
            if not item.get(field):
                gap('отсутствует '+field)
        primary = set()
        implementation=set()
        def anchor(ref):
            path=(root/ref.rsplit(':',2)[0]).resolve()
            implementation.add(path)
            if path in primary or not cite(ref).strip():
                gap('источник исполнения не отделён от требования '+ref)
        for part, rule in item.get('parts',{}).items():
            primary.add((root/rule['requirement'].rsplit(':',2)[0]).resolve())
            if not rule['fact'].strip() or rule['fact'] not in cite(rule['requirement']):
                gap('нет первичного факта '+part)
            if not rule['accept'].strip() or rule['accept'] not in cite(rule['receipt']):
                gap('нет проверки приёмки '+part)
        for rule in item.get('parts',{}).values():
            anchor(rule['receipt'])
        ledger = item.get('ledger',{})
        starts = set(item.get('starts',[]))
        if not any(row.get('kind')=='success' for row in ledger.values()):
            gap('нет независимого критерия успеха')
        if not starts <= ledger.keys():
            gap('нет входа в описи')
        routes = {}
        for branch in item.get('branches',[]):
            key = tuple(branch['key'])
            if len(key)!=3 or not all(isinstance(x,str) and x.strip() for x in key) or key in routes:
                raise ValueError('Неоднозначная тройка '+str(key))
            routes[key] = branch['dst']
            if branch.get('boundary')=='atomic':
                if not branch.get('basis'):
                    gap('не обоснована атомарность '+str(key))
            elif branch.get('boundary') in ('write','effect'):
                for window in ('before','after','late','repeat','replace','empty'):
                    case=branch.get('windows',{}).get(window,{})
                    if not case.get('basis') or not case.get('ref') or not (case.get('outcome') or case.get('excluded')):
                        gap('не разобрана граница '+str(key)+' '+window)
                    else:
                        anchor(case['ref'])
            else:
                gap('не классифицирована граница '+str(key))
            if key[0] not in ledger or branch['dst'] not in ledger:
                gap('нет остатка '+str(key))
            for field in ('ref','accept_ref'):
                ref = branch[field]
                anchor(ref)
            if not all(branch.get(k) for k in ('actor','recipient','effect','role')):
                gap('не прослежена передача '+str(key))
        for branch in item.get('branches',[]):
            for window,case in branch.get('windows',{}).items():
                if case.get('outcome') and tuple(case['outcome']) not in routes:
                    gap('нет продолжения '+window+' '+str(case['outcome']))
        outgoing = {k[0] for k in routes}
        for s,row in ledger.items():
            kind = row.get('kind')
            if not isinstance(row.get('rights'),str) or not row['rights'].strip():
                gap('не установлены полномочия '+s)
            if kind in ('success','stop','choice') and row.get('debt'):
                gap('скрыт действующий долг '+s)
            if kind not in ('owed','pause','choice','success','stop'):
                gap('нет класса '+s)
            if kind in ('owed','pause'):
                if not all(row.get(k) for k in ('debt','owner','reader','wake','record')):
                    gap('не установлено продолжение '+s)
                for k in ('reader','wake','record'):
                    if row.get(k):
                        anchor(row[k])
                if s not in outgoing:
                    gap('тупик с долгом '+s)
        for route in item.get('positive',[]):
            s = route['start']
            if not route['steps'] or not route.get('basis') or s not in ledger:
                gap('неполный положительный контроль '+s)
            for event, case, dst in route['steps']:
                if routes.get((s,event,case))!=dst:
                    gap('потерян рабочий исход '+str((s,event,case,dst)))
                s = dst
        if 'python' not in item:
            # Independent line accounting inside declared executable files only.
            covered=defaultdict(set)
            def cover(ref):
                name,a,b=ref.rsplit(':',2)
                cite(ref)
                covered[(root/name).resolve()].update(range(int(a),int(b)+1))
            for branch in item.get('branches',[]):
                cover(branch['ref'])
                cover(branch['accept_ref'])
            for note in item.get('context',[]):
                if not note.get('basis'):
                    gap('нет основания исключения '+note['ref'])
                else:
                    cover(note['ref'])
            files=item.get('files',[])
            if not files or not implementation<={(root/name).resolve() for name in files}:
                gap('нет полного перечня файлов исполнения')
            for name in files:
                missing=[i for i,line in enumerate(source(name),1)
                         if line.strip() and i not in covered[(root/name).resolve()]]
                if missing:
                    gap('вне разобранных диапазонов '+name+' '+str(missing[:12]))
        if 'python' in item:
            py = item['python']
            source(py['file'])
            if implementation!={(root/py['file']).resolve()}:
                gap('для нескольких файлов нужна опись ветвей')

            if py['rules']==py['wake']:
                gap('смешаны запуск и переход')
            rules, wake = tables(root/py['file'], [py['rules'],py['wake']])
            for key in sorted(routes.keys() | rules.keys() | wake.keys()):
                if key not in rules or rules.get(key)!=routes.get(key):
                    gap('расхождение с кодом '+str(key))
            for s,row in ledger.items():
                if row['kind']=='owed' and not any(k in rules and k[0]==s for k in wake):
                    gap('нет независимого запуска '+s)
    return hashes, gaps


def prepare(spec, root):
    if not spec:
        raise ValueError('Нет намерений')
    hashes, gaps = collect(spec,root)
    packet = dict(intent=spec, files=hashes, gaps=gaps)
    packet['id'] = digest(packet)
    return packet


def match(d, packet, spec, root):
    m = d['model']
    gaps = []
    region = set(d['reachable'])
    goals = {s for s,r in d['rank'].items() if r==0}
    ledger = spec['ledger']
    if m.get('controls_id')!=packet['id']:
        gaps.append('нет привязки к предварительной описи')
    if set(m['starts'])!=set(spec['starts']) or region!=ledger.keys():
        gaps.append('расхождение входов или состояний '+str(sorted(region ^ ledger.keys())))
    if set(m.get('required_parts',[]))!=spec['parts'].keys():
        gaps.append('расхождение состава цели')
    actual = defaultdict(list)
    for k in d['active']:
        e=m['edges'][k]
        if e['src'] in region:
            for case in e['cases'] or []:
                actual[e['src'],e['event'],case].append(k)
    expected={tuple(b['key']):b for b in spec['branches']}
    failures=set(m.get('exclude_future',{}))
    links=defaultdict(set)
    for point in m.get('inventory',[]):
        for edges in point['links'].values():
            links[point['ref']].update(edges)
    for key in sorted(expected.keys() | actual.keys()):
        if key not in expected or len(actual[key])!=1:
            gaps.append(('лишний' if key not in expected else 'пропущен или неоднозначен')+' исход '+str(key))
            continue
        b=expected[key]
        k=actual[key][0]
        e=m['edges'][k]
        if any(e.get(f)!=b[f] for f in ('actor','dst','effect','recipient','role')):
            gaps.append('исполнитель, эффект или получатель '+k)
        if (b['ref'] not in e['refs'] or k not in links[b['ref']] or
                b['accept_ref'] not in e.get('accept_refs',[]) or e.get('handoff') is not True):
            gaps.append('нет связи с кодом или приёмкой '+k)
        if k in failures and b['role']!='failure':
            gaps.append('исключено законное продолжение '+k)
    for route in spec['positive']:
        s=route['start']
        for event,case,t in route['steps']:
            if not any(k not in failures and m['edges'][k]['dst']==t for k in actual[s,event,case]):
                gaps.append('потеря рабочего пути '+str((s,event,case,t)))
            s=t
    for s in sorted(region & ledger.keys()):
        n=m['states'][s]
        row=ledger[s]
        if row.get('rights')!=n.get('rights'):
            gaps.append('расходятся полномочия '+s)
        if set(n['owed'])!=set(row.get('debt',[])) or (row['kind'] in ('owed','pause') and
                (n.get('owner')!=row['owner'] or n.get('wake_ref')!=row['wake'] or
                 n.get('record_ref')!=row['record'] or n.get('reader_ref')!=row['reader'])):
            gaps.append('расходится долг или подхват '+s)
        if (s in goals)!=(row['kind']=='success') or (n.get('terminal')=='stop')!=(row['kind']=='stop'):
            gaps.append('расходится завершение '+s)
        if s in goals:
            if not n.get('version') or not n.get('delivery_versions'):
                gaps.append('нет версии '+s)
            if n.get('recipient')!=spec['recipient'] or n.get('access')!='recipient':
                gaps.append('получатель или права '+s)
            for part,rule in spec['parts'].items():
                if (n.get('accepted',{}).get(part)!={'observed':rule['fact'],'ref':rule['receipt']} or
                        not all(n.get(f,n.get('delivery_versions',{})).get(part)==n.get('version')
                                for f in ('visible_versions','active_versions','target_versions'))):
                    gaps.append('не подтверждена часть '+s+' '+part)
    if spec.get('alternatives'):
        from runpy import run_path
        solve=run_path(str(Path(__file__).with_name('build.py')))['outcomes']
        adj=defaultdict(list)
        for k in d['active']:
            e=m['edges'][k]
            adj[e['src']].append((e['dst'],k))
        variants={}
        for label,rule in spec['alternatives'].items():
            if not rule.get('basis') or not rule.get('states'):
                gaps.append('нет основания альтернативы '+label)
            target=set(rule.get('states',[])) & region
            c,u,_=solve(region,adj,target,set())
            variants[label]=dict(can=sorted(c),must=sorted(u),basis=rule.get('basis'))
        d['goal_sensitivity']=variants
        gaps.append('спорная цель · см. goal_sensitivity')
    return gaps


def levels(d,spec):
    """Project independent ledger onto each ancestor. Never replace the graph."""
    parents=defaultdict(set)
    gaps=[]
    for s,row in spec['ledger'].items():
        chain=row.get('path',[])
        if len(chain)<2 or len(set(chain))!=len(chain):
            gaps.append('нет пути раскрытия '+s)
        for group in chain:
            parents[group].add(s)
    groups=(d.get('refinement') or {}).get('groups',{})
    if groups.keys()!=parents.keys():
        gaps.append('состав уровней '+str(sorted(groups.keys() ^ parents.keys())))
    report={}
    for name,members in parents.items():
        group=groups.get(name,{})
        entries=set(spec['starts']) & members
        exits=[]
        for b in spec['branches']:
            src=b['key'][0]
            if src not in members and b['dst'] in members:
                entries.add(b['dst'])
            if src in members and b['dst'] not in members:
                exits.append(b['key'])
        report[name]=dict(entries=sorted(entries),exits=exits,
                          debts={s:spec['ledger'][s].get('debt',[]) for s in sorted(members)})
        for s in members:
            chain=spec['ledger'][s]['path']
            i=chain.index(name)
            if (group.get('parent')!=(chain[i-1] if i else None) or
                    group.get('state')!=(s if i==len(chain)-1 else None)):
                gaps.append('подмена уровня '+name+' · '+s)
        actual=[]
        for k in group.get('exits',[]):
            e=d['model']['edges'][k]
            actual.extend([[e['src'],e['event'],c] for c in e['cases'] or []])
        if entries!=set(group.get('entries',[])) or sorted(actual)!=sorted(exits):
            gaps.append('расхождение границы '+name)
    return report,gaps


def progress(d):
    m=d['model']
    region=set(d['reachable'])
    owed={s for s in region if m['states'][s]['owed']}
    adj=defaultdict(list)
    for k in sorted(d['active']):
        e=m['edges'][k]
        adj[e['src']].append((e['dst'],k))
    result={}
    for label,calc in [('strict',d),('conditional',d['suffix'])]:
        if not calc:
            continue
        bad=owed-set(calc['must'])
        lost=set(m.get('exclude_future',{})) if label=='conditional' else set()
        row=dict(obligations=sorted(owed),outstanding=sorted(bad),no_path=sorted(owed-set(calc['can'])),
                 obligations_must=not bad if owed else None)
        if bad:
            paths={s:[] for s in m['starts']}
            queue=list(paths)
            for s in queue:
                if s in bad:
                    break
                for t,k in adj[s]:
                    if t not in paths:
                        paths[t]=paths[s]+[k]
                        queue.append(t)
            v=s
            seen={}
            trail=[]
            must=set(calc['must'])
            while v not in seen:
                seen[v]=len(trail)
                step=next(((t,k) for t,k in adj[v] if t not in must and k not in lost),None)
                if step is None:
                    break
                v,k=step
                trail.append(k)
            row['example']=dict(prefix=paths[s],start=s,trail=trail,end=v,cycle_at=seen[v] if step else None,
                reason='цикл' if step else 'остановка' if m['states'][v].get('terminal')=='stop' else 'тупик')
        result[label]=row
    return result


def finish(d,packet,errors,partial,root):
    gaps=list(errors)
    m=d['model']
    intent=m.get('intent',m['title'])
    projection={}
    if partial:
        gaps.append('явно выбран только расчёт графа')
    elif not packet or intent not in packet['intent']:
        gaps.append('нет предварительной описи --controls для '+intent)
    else:
        spec=packet['intent'][intent]
        try:
            gaps.extend(match(d,packet,spec,root))
            projection,missing=levels(d,spec)
            gaps.extend(missing)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            gaps.append('неполная разметка · '+str(exc))
    if not d['inventory'] or any(d['inventory'][k] for k in ('mismatch','unmapped','unlinked','incomplete','gaps')):
        gaps.append('неполная двусторонняя привязка исходов')
    if not d['refinement']:
        gaps.append('нет дерева раскрытия')
    else:
        gaps.extend(d['refinement']['gaps'])
    if not d['rank']:
        gaps.append('нет достижимой подтверждённой цели, требуется разбор')
    if d.get('losses') or d['unknown'] or d['issues'] or d['unsafe'] or d['warning']:
        gaps.append('открытые замечания к модели или охвату')
    if d.get('baseline') and d['coverage_status']=='не установлено':
        gaps.append('не закрыты проверки --baseline')
    if d.get('preflight') and (d['preflight']['gaps'] or any(
            x['status'] not in ('traced','excluded') for x in d['preflight']['followup'])):
        gaps.append('не завершён разбор описи исходников')
    if any(d['suffix'].get(k) for k in ('last_exit','protected','unclassified')):
        gaps.append('проверьте ограничения будущих событий')
    if not d['convergence']['strict']['obligations']:
        gaps.append('область действующих обязательств пуста')
    if gaps and d.get('refinement'):
        for group in d['refinement']['groups'].values():
            group['transfer']='не установлено'
    d['audit_status']='graph_only' if partial else 'incomplete' if gaps else 'checked_scope'
    d['independent_controls']=dict(id=packet and packet['id'],findings=gaps,levels=projection)
    if not gaps:
        d['coverage_status']='сверены заявленные границы'
    if gaps:
        d['warning']=True
        d['coverage_status']='не установлено'
    titles={'graph_only':'только граф','incomplete':'аудит не завершён','checked_scope':'сверены заявленные границы'}
    lines=['## Полнота аудита · '+titles[d['audit_status']],
           'Результаты ниже относятся к графу. Соответствие исполняемому коду требует проверки аналитиком.']
    lines.extend('Пробел · '+g for g in gaps[:25])
    if len(gaps)>25:
        lines.append('Все замечания в analysis.json · '+str(len(gaps)))
    for mode,row in d['convergence'].items():
        lines.append(f"{mode} · состояний с долгом {len(row['obligations'])} · вне MUST {len(row['outstanding'])} · без пути {len(row['no_path'])}")
        if row.get('example'):
            lines.append('Сходимость опровергнута на графе · см. путь ниже')
    return '\n\n'.join(lines)


def load(path,root,intents,forbidden=()):
    if not path:
        return None,[]
    try:
        packet=read(path)
        if prepare(packet['intent'],root)!=packet or set(intents)!=set(packet['intent']):
            return None,['изменились источники, состав намерений или опись']
        excluded={p.resolve() for p in (path,*forbidden) if p}
        if any((root/name).resolve() in excluded for name in packet['files']):
            return None,['опись ссылается на саму разметку']
        return packet,packet['gaps']
    except (ValueError, KeyError, TypeError, AttributeError, OSError, SyntaxError, IndexError) as exc:
        return None,['непригодная опись · '+str(exc)]


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('plan','root','output'):
        parser.add_argument(name,type=Path)
    opt=parser.parse_args()
    packet=prepare(read(opt.plan),opt.root.resolve())
    with opt.output.open('x',encoding='utf8') as f:
        json.dump(packet,f,ensure_ascii=False,indent=2)
    print(packet['id'])
    if packet['gaps']:
        print(*packet['gaps'],sep='\n')
        raise SystemExit(2)
