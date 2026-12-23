"""Read a finite dispatch relation without importing the project."""
import ast
import hashlib
import json
import runpy
import sys
from collections import defaultdict
from pathlib import Path


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.strip():
        return node.value
    raise ValueError(f'не установлено, требуется строковый литерал на строке {node.lineno}')


def reference(root, ref, hashes):
    name, lo, hi = ref.rsplit(':', 2)
    path = (root / name).resolve()
    if Path(name).is_absolute() or root not in path.parents or not path.is_file():
        raise ValueError(ref)
    raw = path.read_bytes()
    if not 1 <= int(lo) <= int(hi) <= len(raw.splitlines()):
        raise ValueError(ref)
    hashes[name] = hashlib.sha256(raw).hexdigest()


def extract(root, spec):
    if 'branches' in spec:
        if 'file' in spec:
            raise ValueError('Выберите один источник переходов')
        rows = dict(rules={}, wake={})
        hashes = {}
        for branch in spec['branches']:
            k = tuple(branch['key'])
            if len(k)!=3 or k in rows['rules'] or not all(isinstance(v,str) and v.strip() for v in (*k,branch['dst'])):
                raise ValueError('Нужны разные тройки и явные адресаты')
            reference(root, branch['ref'], hashes)
            rows['rules'][k] = (branch['dst'], branch['ref'])
            if branch.get('trigger'):
                reference(root, branch['wake_ref'], hashes)
                rows['wake'][k] = (branch['trigger'], branch['wake_ref'])
        return rows, hashes
    if spec['rules']==spec['wake']:
        raise ValueError('Разделите правила и источники запуска')
    path = (root / spec['file']).resolve()
    if root not in path.parents or path.suffix != '.py':
        raise ValueError('Нужен файл Python внутри корня')
    raw = path.read_bytes()
    tree = ast.parse(raw, filename=spec['file'])
    rows = {}
    for name in ('rules', 'wake'):
        symbol = spec[name]
        bindings = [n for n in tree.body if isinstance(n, ast.Assign)
                    and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                    and n.targets[0].id == symbol]
        if len(bindings) != 1 or not isinstance(bindings[0].value, ast.Dict):
            raise ValueError('не установлено, требуется одно объявление словаря '+symbol)
        table = bindings[0].value
        rows[name] = {}
        for k, v in zip(table.keys, table.values):
            if not isinstance(k, ast.Tuple) or len(k.elts) != 3:
                raise ValueError('не установлено, нужен ключ (состояние, событие, случай)')
            key = tuple(map(literal, k.elts))
            if key in rows[name]:
                raise ValueError('Повтор ключа '+str(key))
            rows[name][key] = (literal(v), f"{spec['file']}:{k.lineno}:{v.end_lineno}")
    return rows, {spec['file']:hashlib.sha256(raw).hexdigest()}


def inspect(spec, root, engine, result=None):
    rows, digest = extract(root, spec)
    rules, wake = rows['rules'], rows['wake']
    starts = set(spec['starts'])
    if not starts or not spec['targets'] or not spec['source'].strip() or not spec['recipient'].strip():
        raise ValueError('Укажите входы, трактовки цели, получателя и первоисточник')
    adj = defaultdict(list)
    for k, (t, _) in rules.items():
        adj[k[0]].append((t, k))
    paths = engine['walk'](sorted(starts), adj)
    region = set(paths)
    findings = []

    def gap(kind, state, detail):
        findings.append(dict(kind=kind, state=state, prefix=paths.get(state), detail=detail))

    for k in sorted(wake.keys() - rules.keys()):
        gap('wake_without_rule', k[0], [k, wake[k]])
    for s in sorted(region - spec['ledger'].keys()):
        gap('unclassified', s, 'нет независимой записи')
    for s, row in spec['ledger'].items():
        if s not in region:
            gap('unreached', s, row)
        elif row['kind'] == 'owed':
            for field in ('owner', 'record', 'reader', 'acceptance'):
                if not row.get(field):
                    gap('unknown', s, field)
            for event, case in row.get('required_wake', []):
                if (s,event,case) not in wake or (s,event,case) not in rules:
                    gap('missing_trigger', s, [event,case])
            if not adj[s]:
                gap('dead_end', s, row)
            elif not any(k in wake for _, k in adj[s]):
                gap('silent', s, row)
        elif row['kind'] not in ('choice', 'stop', 'success', 'pause'):
            gap('unknown', s, row)
    positive = set()
    for route in spec['positive']:
        s = route['start']
        if not route['steps'] or s not in region or not route.get('basis'):
            gap('control_input', s, route)
        for event, case, dst in route['steps']:
            k = (s, event, case)
            if rules.get(k, (None,))[0] != dst:
                gap('control_missing', s, [k, dst, rules.get(k)])
                break
            positive.add((k,dst))
            s = dst
    if not spec['positive']:
        gap('no_control', None, [])
    owed = {s for s in region if spec['ledger'].get(s, {}).get('kind') in ('owed','pause')}
    silent = {f['state'] for f in findings if f['kind']=='silent'}
    waiting = defaultdict(list, {s:list(a) for s,a in adj.items()})
    for s in silent:
        waiting[s].append((s, 'silence'))
    targets = {}
    for label, target in spec['targets'].items():
        goals = set(target['states']) & region
        if (not target.get('basis') or not goals or goals & owed or
                any(spec['ledger'].get(s,{}).get('kind')!='success' for s in goals)):
            gap('goal_evidence', None, label)
        can, must, _ = engine['outcomes'](region, adj, goals, set())
        _, robust, _ = engine['outcomes'](region, waiting, goals, set())
        targets[label] = dict(can=sorted(can), must=sorted(must), residual=sorted(owed-must),
                              must_if_silent=sorted(robust), lost_if_silent=sorted(must-robust))
    if result is not None:
        m = result['model']
        actual = defaultdict(set)
        retained = set()
        if set(m['starts']) != starts:
            gap('inputs', None, m['starts'])
        reached=set(result['reachable'])
        for i in sorted(result['active']):
            edge = m['edges'][i]
            s = edge['src']
            if s not in reached:
                continue
            if edge['cases'] is None:
                gap('unknown_guard', s, i)
            for case in edge['cases'] or []:
                k = (s, edge['event'], case)
                actual[k].add(edge['dst'])
                if i not in m.get('exclude_future',{}):
                    retained.add((k,edge['dst']))
        for k,t in sorted(positive-retained):
            if t in actual.get(k,set()):
                gap('positive_filtered',k[0],[k,t])
        for k,(t,ref) in rules.items():
            if k[0] in region and t not in actual.get(k, set()):
                gap('missing_edge', k[0], [k,t,ref])
        for k, dests in actual.items():
            for t in dests:
                if rules.get(k, (None,))[0] != t:
                    gap('unsupported_edge', k[0], [k,t])
        for s in sorted(owed):
            if not m['states'].get(s,{}).get('owed'):
                gap('lost_debt', s, spec['ledger'][s])
        if len(targets)!=1 or set(next(iter(spec['targets'].values()))['states']) & region != {
                s for s in result['reachable'] if result['rank'].get(s)==0}:
            gap('goal_review', None, sorted(targets))
    return dict(origin='annotated' if 'branches' in spec else 'literal',sha256=digest, source=spec['source'], recipient=spec['recipient'],
                targets=targets, findings=findings, ledger=spec['ledger'],
                transitions=[dict(key=k,dst=t,ref=ref,wake=wake.get(k)) for k,(t,ref) in rules.items()])


def convergence(result, paths, adj, goals, stops, lines):
    region = set(paths)
    live = region - goals - stops
    # Keep the original domain even for hypothetical future exclusions.
    ledger = (result.get('independent_controls') or {}).get('ledger', {})
    obligations = {s for s in live if ledger.get(s,{}).get('kind') in ('owed','pause')} if ledger else {
        s for s in live if result['model']['states'][s]['owed']}
    summary = {}
    for label, data in [('strict', result), ('conditional', result['suffix'])]:
        if not data:
            continue
        cuts = set(result['model'].get('exclude_future', {})) if label=='conditional' else set()
        must=set(data['must'])
        residual = live - must
        debt = obligations - must
        row = dict(obligations=sorted(obligations), outstanding=sorted(debt),
                   obligations_must=not debt if obligations else None, checked=sorted(live), residual=sorted(residual),
                   no_path=sorted(live-set(data['can'])), all_must=not residual if live else None)
        if residual:
            s = min(debt or residual, key=lambda x:(len(paths[x]),x))
            seen, trail, v = {}, [], s
            while v not in seen:
                seen[v] = len(trail)
                step = next(((t,k) for t,k in adj[v] if k not in cuts and t not in must), None)
                if step is None:
                    break
                v, edge = step
                trail.append(edge)
            row['example'] = dict(prefix=paths[s], start=s, trail=trail, end=v,
                                  cycle_at=seen[v] if step else None,
                                  reason='цикл' if step else 'остановка' if v in stops else 'тупик')
        summary[label] = row
        lines.append(f"{label} · вне MUST {len(residual)} из {len(live)} незавершённых · без пути {len(row['no_path'])}")
        lines.append(f"С действующим долгом · {len(obligations)} · вне MUST {len(debt)}")
        if residual:
            lines.append(str(row['example']))
    result['convergence'] = summary


if __name__ == '__main__':
    engine = runpy.run_path(str(Path(__file__).with_name('build.py')))
    specs = json.loads(Path(sys.argv[1]).read_text(), object_pairs_hook=engine['unique'])
    print(json.dumps({k:inspect(v, Path(sys.argv[2]).resolve(), engine) for k,v in specs.items()},
                     ensure_ascii=False, indent=2))
