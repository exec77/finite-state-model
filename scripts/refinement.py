"""Audit a hierarchy without replacing any concrete path by a summary edge."""
from collections import defaultdict, deque


def shortest(region, must, stops, adj, paths, cuts):
    """Shortest full prefix + allowed cycle, or prefix ending in a blocked state."""
    bad = region - set(must)
    best = None
    for s in sorted(bad, key=lambda x: (len(paths[x]), x)):
        if best and len(paths[s]) >= best[0]:
            break
        if not any(k not in cuts for _, k in adj[s]):
            best = len(paths[s]), s, [], 'законный конец' if s in stops else 'тупик'
            continue
        queue = deque([(s, [])])
        seen = {s}
        while queue:
            v, route = queue.popleft()
            if best and len(paths[s])+len(route)+1 >= best[0]:
                break
            for t, k in adj[v]:
                if k in cuts or t not in bad:
                    continue
                if t == s:
                    best = len(paths[s])+len(route)+1, s, route+[k], 'цикл'
                    queue.clear()
                    break
                if t not in seen:
                    seen.add(t)
                    queue.append((t, route+[k]))
    if best:
        _, s, cycle, kind = best
        return dict(prefix=paths[s], state=s, cycle=cycle, kind=kind)


def audit(m, adj, paths, stops, strict, suffix, inventory, uncertain):
    region = set(paths)
    edges = m['edges']
    incoming = defaultdict(set)
    for s in region:
        for t, _ in adj[s]:
            incoming[t].add(s)
    groups = {}
    seen = set()
    leaves = set()
    gaps = []
    lines = ['## Раскрытие и обратная проверка',
             'Все оценки относятся к конечному графу. Внутренние переходы сохранены.']
    modes = {'strict': strict}
    if suffix:
        modes['conditional'] = suffix
    examples = {}
    modes = {key:dict(data, can=set(data['can']), must=set(data['must']))
             for key, data in modes.items()}
    for mode, data in modes.items():
        cuts = m.get('exclude_future', {}) if mode == 'conditional' else {}
        examples[mode] = shortest(region, data['must'], stops, adj, paths, cuts)
        rank = data['rank']
        for s, r in rank.items():
            if r:
                child = [rank[t] for t, k in adj[s] if k not in cuts]
                if not child or r != max(child)+1:
                    raise ValueError('Неверный ранг '+s)
    if uncertain:
        gaps.append('Есть нарушения, пробелы или неизвестные условия графа')
    if inventory is None or any(inventory[k] for k in ('mismatch','unmapped','unlinked','incomplete')):
        gaps.append('Двусторонняя опись отсутствует или неполна')

    def visit(node, parent):
        name = node['id']
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise ValueError('Нужны уникальные ID раскрытия')
        seen.add(name)
        before = len(gaps)
        def gap(msg):
            gaps.append(name+' · '+msg)
        if not isinstance(node.get('basis'), str) or not node['basis'].strip():
            gap('нет основания границы')
        if not isinstance(node.get('remaining', []), list):
            raise ValueError('Остаток должен быть списком · '+name)
        for item in node.get('remaining', []):
            gap('остаток — '+item)
        children = node.get('children', [])
        if 'state' in node:
            s = node['state']
            if 'children' in node or s not in region or s in leaves:
                raise ValueError('Проверьте принадлежность состояния '+s)
            leaves.add(s)
            states = {s}
            actual = {k:[t, edges[k]['effect']] for t,k in adj[s]}
            expected = node.get('outcomes', {})
            for k in sorted(actual.keys() | expected.keys()):
                if k not in actual or expected.get(k) != actual[k]:
                    gap('расхождение исхода '+k+' · граф '+str(actual.get(k)))
        else:
            states = set()
            for child in children:
                states.update(visit(child, name))
            if not states:
                gap('нет раскрытия')
        entries = {s for s in states if s in m['starts'] or incoming[s]-states}
        exits = {k for s in states for t,k in adj[s] if t not in states}
        if 'state' not in node:
            for field, actual in [('entries', entries), ('exits', exits)]:
                if field not in node or set(node[field]) != actual:
                    gap(field+' · ожидалось '+str(node.get(field))+' · граф '+str(sorted(actual)))
        if parent is None and states != region:
            gap('нет листьев для '+str(sorted(region-states)))
        row = dict(parent=parent, entries=sorted(entries), exits=sorted(exits), size=len(states),
                   consistent=len(gaps)==before)
        groups[name] = row
        for mode, data in modes.items():
            can = states & data['can']
            must = states & data['must']
            if children:
                # Carry only ranks certified at leaves, never collapse internal loops.
                certified = set().union(*(groups[c['id']][mode]['certified'] for c in children))
            else:
                certified = must
            if not row['consistent']:
                certified = set()
            verdict = ('не установлено' if not row['consistent'] else
                       'неизбежно при условиях' if certified == states and mode == 'conditional' else
                       'неизбежно' if certified == states else 'опровергнуто для части или всех состояний')
            row[mode] = dict(certified=sorted(certified), graph_verdict=verdict, no_path=sorted(states-can), possible_only=sorted(can-must),
                             must=sorted(must), entry_rank={s:data['rank'].get(s) for s in sorted(entries)})
            if 'state' not in node:
                lines.append(f"{name} · {mode} · CAN {len(can)}/{len(states)} · MUST {len(must)}/{len(states)} · без пути {len(states-can)} · перенос по дереву — {verdict}")
        if 'state' in node:
            row['state'] = node['state']
        return states

    visit(m['refinement'], None)
    for mode, example in examples.items():
        if example:
            lines.append(f"{mode} · кратчайший вход {example['prefix']} → {example['state']} · {example['kind']} {example['cycle']}")
    lines.append('Перенос вывода на реализацию не установлен. Нужна смысловая сверка условий, прав и совместного результата.')
    lines.extend(gaps)
    return dict(groups=groups, gaps=gaps, counterexamples=examples), lines
