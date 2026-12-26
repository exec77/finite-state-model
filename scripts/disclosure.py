"""Re-read source outcomes independently of transitions. Never import project code."""
import argparse
import hashlib
import json
import runpy
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def extract(root, files):
    root = root.resolve()
    anchors = {}
    hashes = {}
    for name in sorted(set(files)):
        p = (root/name).resolve()
        if root not in p.parents or not p.is_file() or str(p.relative_to(root)) != name:
            raise ValueError(name)
        data = p.read_bytes()
        hashes[name] = hashlib.sha256(data).hexdigest()
        # A line anchor also catches writes and languages without an AST adapter.
        for i, line in enumerate(data.splitlines(), 1):
            if line.strip():
                anchors[f'{name}:{i}:line'] = {}
    scan = runpy.run_path(str(HERE/'inventory.py'))['scan']
    for point in scan(root, [f for f in hashes if f.endswith('.py')]):
        for outcome in point['outcomes']:
            anchors[point['ref'].rsplit(':',1)[0]+':'+point['point']+':'+outcome] = {}
    return dict(files=hashes, anchors=anchors, intents={})


def covers(refs, point):
    for ref in refs:
        file, a, b = ref.rsplit(':', 2)
        if point.startswith(file+':'):
            line = point[len(file)+1:].split(':')[0]
            if line.isdigit() and int(a) <= int(line) <= int(b):
                return True
    return False


def filled(row, names):
    return all(isinstance(row.get(k), str) and row[k].strip() for k in names.split())


def review(data, fresh, book, prior, walk, shortest):
    m = data['model']
    ident = m.get('intent', m['title'])
    spec = book.get('intents', {}).get(ident, {})
    states = set(data['reachable'])
    starts = set(m['starts'])
    goals = {s for s, rank in data['rank'].items() if rank == 0}
    stops = {s for s in states if m['states'][s].get('terminal') == 'stop'}
    edges = {k:m['edges'][k] for k in data['active'] if m['edges'][k]['src'] in states}
    adj = defaultdict(list)
    for k,e in edges.items():
        adj[e['src']].append((e['dst'], k))
    paths = walk(sorted(starts), adj)
    gaps = defaultdict(list)
    linked = set()
    anchors = fresh['anchors']
    rows = spec.get('outcomes', {})
    if not anchors or fresh['files'] != book.get('files'):
        gaps['*'].append('Нет независимого среза или изменён исходник')
    if not filled(spec,'requirement scope positive near_miss') or spec.get('positive') == spec.get('near_miss'):
        gaps['*'].append('Нужно требование, охват и два различимых контроля')
    if goals != set(spec.get('goals', [])) or starts != set(spec.get('starts', [])):
        gaps['*'].append('Сверить входы и критерий успеха')
    expected = spec.get('success',{})
    if (not expected and goals) or any(not isinstance(fields,dict) or not fields or
            any(k not in m['states'][s] or m['states'][s][k] != v for k,v in fields.items())
            for s,fields in expected.items() if s in states) or set(expected) != goals:
        gaps['*'].append('Нет совпадения с независимо заданными фактами успеха')
    if not rows:
        gaps['*'].append('Нет исходов из кода')
    used = defaultdict(set)
    for rid,row in rows.items():
        s = row.get('from')
        where = s if s in states else '*'
        points = row.get('points', [])
        for point in points:
            used[point].add(rid)
        if s not in states or not points or not set(points) <= anchors.keys():
            gaps[where].append(rid+' · отсутствует состояние или опора в коде')
            continue
        if not filled(row, 'condition effect continuation'):
            gaps[s].append(rid+' · не разобран исход')
        if row.get('open'):
            gaps[s].append(rid+' · '+str(row['open']))
        if row.get('kind') == 'end':
            if s not in goals | stops or adj[s]:
                gaps[s].append(rid+' · проверить завершение')
            continue
        matches = [k for k,e in edges.items() if isinstance(e.get('origins'),list) and rid in e['origins']
                   and (s,row.get('to'),row.get('event')) == (e['src'],e['dst'],e['event'])
                   and row.get('case') in (e['cases'] or [])
                   and all(covers(e['refs'],p) for p in points)]
        if len(matches) != 1:
            gaps[s].append(rid+' · нет однозначной передачи')
        else:
            linked.add((matches[0], row['case']))
        if any(k in data['loops'] for k in matches) and not filled(row,'remaining recurrence'):
            gaps[s].append(rid+' · проверить сохранение долга и повторяемость')
        if not filled(row,'atomic progress'):
            gaps[s].append(rid+' · раскрыть действие и основание продвижения')
    reviewed = {r.get('from') for r in rows.values()}
    for s in states:
        if s not in reviewed:
            gaps[s].append('Нет независимого разбора исходов')
    for point in anchors:
        if not used[point]:
            # File names may contain spaces.
            reason = spec.get('excluded',{}).get(point)
            if not isinstance(reason,str) or not reason.strip():
                gaps['*'].append('Разобрать '+point)
    for k,e in edges.items():
        if (not e['cases'] or any((k,c) not in linked for c in e['cases'])
                or set(e.get('origins',[]))-rows.keys()):
            gaps[e['src']].append(k+' · нет обратной привязки')
    orders = spec.get('orders',{})
    for key, pair in orders.items():
        s = pair.get('from')
        if s not in states:
            gaps['*'].append(key+' · отсутствует начало порядков')
            continue
        routes = pair.get('routes',[])
        if len(routes)<2 or any(not route for route in routes) or len({r[0] for r in routes if r})<2:
            gaps[s].append(key+' · нужны разные порядки')
        for route in routes:
            current = s
            for rid in route:
                row = rows.get(rid,{})
                if row.get('from') != current or not any(
                        (k,row.get('case')) in linked and rid in e.get('origins',[])
                        for k,e in edges.items()):
                    gaps[s].append(key+' · потерян порядок у '+str(rid))
                    break
                current = row.get('to')
    for key, finding in spec.get('findings',{}).items():
        if finding not in rows:
            gaps['*'].append(key+' · наблюдение вне модели')
    old = (prior or {}).get('disclosure', {})
    changes = {}
    if prior:
        if set(old.get('files',{}))-fresh['files'].keys():
            gaps['*'].append('Сократилась область исходников')
        if set(old.get('loops',[]))-set(data['loops']) and not filled(spec,'loop_change'):
            gaps['*'].append('Обосновать исчезновение возвратов')
        def projection(state):
            return m['states'].get(state,{}).get('parent_state',state)
        for rid,signature in old.get('signatures',{}).items():
            if rid in rows:
                continue
            children = [r for r in rows.values() if r.get('parent') == rid]
            subgraph = defaultdict(list)
            for child in children:
                subgraph[child.get('from')].append((child.get('to'),rid))
            entries = [v for v in subgraph if projection(v)==signature[0]]
            reached = walk(entries,subgraph)
            if children and not any(child.get('from') in reached and projection(child.get('to'))==signature[3]
                                    for child in children):
                gaps['*'].append(rid+' · проверить вход и выход раскрытия')
        for rid, signature in old.get('signatures',{}).items():
            if rid in rows and signature != [rows[rid].get(k) for k in ('from','event','case','to','points')]:
                gaps['*'].append(rid+' · заменён смысл исхода, выделить детей')
        for key,pair in old.get('orders',{}).items():
            if pair != orders.get(key) and not filled(spec,'orders_change'):
                gaps['*'].append(key+' · сверить изменение порядков')
        for key in set(old.get('findings',{}))-spec.get('findings',{}).keys():
            gaps['*'].append(key+' · пропало наблюдение')
        if not old:
            gaps['*'].append('Предыдущий уровень без независимой сверки')
        for rid in set(old.get('outcomes',[]))-rows.keys():
            children = [r for r in rows.values() if r.get('parent') == rid]
            if not children:
                gaps['*'].append(rid+' · потерян исход родителя')
        for s in set(prior['reachable'])-states:
            if not any(projection(v)==s for v in states):
                gaps['*'].append(s+' · потерян контекст')
        for s in states:
            parent = m['states'][s].get('parent_state',s)
            if parent not in prior['reachable']:
                gaps[s].append('Нет родительского состояния')
            else:
                changes[s] = {field:[parent in prior[field],s in data[field]] for field in ('can','must')}
        if not filled(spec,'delta') or prior['model'] == m and old.get('outcomes') == sorted(rows) and old.get('gaps') == dict(gaps):
            gaps['*'].append('Нужны новые свидетельства раскрытия')
    if set(book.get('anchors',{})) != set(anchors):
        gaps['*'].append('Состав исходных точек изменён')
    if data['issues'] or data['unknown'] or data['unsafe'] or (data.get('refinement') or {}).get('gaps'):
        gaps['*'].append('Проверить замечания основного расчёта')
    result = dict(gaps=dict(gaps), outcomes=sorted(rows), changes=changes)
    result['signatures'] = {k:[v.get(f) for f in ('from','event','case','to','points')] for k,v in rows.items()}
    result['files'] = fresh['files']
    result['loops'] = sorted(data['loops'])
    result['orders'] = orders
    result['findings'] = spec.get('findings',{})
    for label,calc,cuts in [('strict',data,set()),('conditional',data['suffix'],set(m.get('exclude_future',{})))]:
        if not calc:
            continue
        reverse = defaultdict(list)
        for k,e in edges.items():
            if k not in cuts and e['src'] not in goals:
                reverse[e['dst']].append((e['src'],k))
        affected = set(states) if '*' in gaps else set(walk(gaps,reverse))
        good = set(calc['must'])
        witness = shortest(states,good,stops,adj,paths,cuts)
        result[label] = dict(unresolved=sorted(affected & good),
                             supported_in_model=sorted(good-affected), witness=witness,
                             no_path=sorted(states-set(calc['can'])))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('files',nargs='+')
    args = parser.parse_args()
    print(json.dumps(extract(args.root,args.files),ensure_ascii=False,indent=2))


def apply(result, reports, book, root, prior, walk):
    fresh = extract(root, book.get('files',{}))
    shortest = runpy.run_path(str(HERE/'refinement.py'))['shortest']
    pending = False
    extra = book.get('intents',{}).keys()-{d['model'].get('intent', d['model']['title']) for d in result}
    for i,d in enumerate(result):
        key = d['model'].get('intent', d['model']['title'])
        audit = review(d, fresh, book, prior.get(key), walk, shortest)
        if extra:
            audit['gaps'].setdefault('*',[]).append('Нет намерений в графе '+str(sorted(extra)))
            for group in ('strict','conditional'):
                if group in audit:
                    block=audit[group]
                    block['unresolved'] += block['supported_in_model']
                    block['supported_in_model']=[]
        d['disclosure'] = audit
        gaps = audit['gaps']
        if (gaps or d['warning'] or (d['model'].get('required_parts') and not d.get('baseline')) or (d.get('baseline') and d['coverage_status'] == 'не установлено')
                or d.get('losses') or any(d['suffix'].get(k) for k in ('last_exit','protected','unclassified'))
                or (d.get('preflight') or {}).get('gaps') or d.get('inventory') and
                any(d['inventory'].get(k) for k in ('mismatch','unmapped','unlinked','incomplete','gaps'))):
            pending = True
            d['warning'] = True
            d['coverage_status'] = 'не установлено'
            reports[i] = reports[i].replace('Охват · представленные проверки пройдены','Охват · не установлено')
        audit['status'] = 'открыто' if d['warning'] else 'сверка описи пройдена в заданных границах'
        lines = ['## Неизбежность полного результата · '+key]
        for name,label in [('strict','Строго'),('conditional','После восстановления')]:
            if name not in audit:
                continue
            item = audit[name]
            w = item['witness']
            if w:
                lines.append(label+' · гарантия на графе опровергнута. '+w['kind']+' в '+w['state']+
                             ' · вход '+str(w['prefix'])+' · повтор '+str(w['cycle']))
            else:
                lines.append(label+' · на графе неизбежно.')
            lines.append('Без пути '+str(len(item['no_path']))+' · положительных состояний с пробелами '+str(len(item['unresolved'])))
        lines.append('Сверка исходов · '+audit['status'])
        lines.append('Охват реализации · '+d['coverage_status']+'. Реализуемость путей и полноту исходников проверяет аналитик.')
        for s,why in list(gaps.items())[:5]:
            lines.append(s+' · '+why[0])
        reports[i] = '\n\n'.join(lines)+'\n\n'+reports[i]
    return pending
