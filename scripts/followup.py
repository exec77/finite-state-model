"""Keep independent warning identities through triage and graph verification."""
from collections import Counter
import json
from pathlib import Path


def load_scans(files):
    """Prefix paths from nested scan roots and deduplicate exact keys."""
    if not files:
        return None
    points, signals, readers = {}, {}, {}
    visited=set()
    for arg in files:
        prefix, sep, path = str(arg).partition('=')
        if not sep:
            prefix, path = '', prefix
        if prefix and (Path(prefix).is_absolute() or '..' in Path(prefix).parts):
            raise ValueError('Нужен относительный префикс')
        prefix = prefix.rstrip('/')+'/' if prefix else ''
        raw = json.loads(Path(path).read_text(encoding='utf8'))
        rows = raw['inventory'] if isinstance(raw,dict) else raw
        if isinstance(raw,dict):
            visited.update(prefix+f for f in raw.get('files',[]) if isinstance(f,str))
        for row in rows:
            key = prefix+row['ref'],row['symbol'],row['point']
            points[key] = dict(zip(('ref','symbol','point'),key))
        hints = raw.get('signals', {}) if isinstance(raw,dict) else {}
        for key, row in hints.get('handlers', {}).items():
            signals[prefix+key] = dict(symbol=row['symbol'],
                copied=row.get('copied',[]), cleared=row.get('cleared',[]),
                fields={k:[prefix+x for x in refs] for k,refs in row['fields'].items()},
                calls=[prefix+x for x in row['calls']],
                exits=[[prefix+x,kind] for x,kind in row['exits']])
        for key, group in hints.get('readers', {}).items():
            for r in group:
                readers.setdefault(key,{})[prefix+r['ref'],r['symbol'],r['condition']] = dict(r,ref=prefix+r['ref'])
        del rows, raw
    return dict(inventory=list(points.values()), handlers=signals, files=sorted(visited),
                readers={k:list(v.values()) for k,v in readers.items()})


def outline(model, handlers, source):
    source = source or {}
    rows = {}
    for item in handlers:
        key = item['id']
        hints = source.get('handlers',{}).get(key,{})
        rows[key] = dict(id=key, priority='write' if hints.get('fields') else
                         'exit' if hints.get('exits') else 'call' if hints.get('calls') else 'unclassified',
                         hints=hints)
    cases, used = [], set()
    for item in model.get('audit_plan', []):
        kind = item['kind']
        if kind not in ('exceptions','transfers','retries'):
            continue
        row = dict(rows.get(item['id'], {}) if kind=='exceptions' else {})
        if kind=='exceptions':
            used.add(item['id'])
        row.update(kind=kind, id=item['id'], variant=item.get('variant',''), refs=item.get('refs',[]))
        row['status'] = 'pending'
        if item.get('exclude') is True or 'open' in item:
            row.update(status='excluded' if item.get('exclude') else 'open',
                       reason=item.get('basis') if item.get('exclude') else item.get('open'))
        cases.append(row)
    for row in rows.values():
        if row['id'] in used:
            continue
        row.update(kind='exceptions', variant='', status='unreviewed')
        cases.append(row)
    readers = source.get('readers',{})
    guards = {name for name, group in readers.items() if any(r['condition'] for r in group)}
    guard_counts = {name:sum(r['condition'] for r in readers[name]) for name in guards}
    for row in cases:
        fields = row.get('hints',{}).get('fields',{})
        row['reader_fields'] = sorted(name for name in fields if readers.get(name))
        row['guard_fields'] = sorted(guards.intersection(fields))
        row['candidate_counts'] = {name:guard_counts[name] for name in row['guard_fields']}
        hints = row.get('hints', {})
        row['risk'] = ('retention_candidate' if hints.get('copied') and hints.get('cleared')
                       else 'selection' if row['guard_fields'] else 'write' if fields else 'other')
    def priority(row):
        return (['retention_candidate','selection','write','other'].index(row['risk']),
                not bool(row['reader_fields']),row['id'])
    return sorted(cases, key=priority)


def finish(plan, boundaries):
    outcomes = boundaries.get('continuations', [])
    by_case = {}
    for i, outcome in enumerate(outcomes):
        by_case.setdefault(tuple(outcome['key']), []).append(i)
    incomplete = {tuple(key) for key in plan['incomplete']}
    for row in plan['followup']:
        key = [row['kind'],row['id'],row['variant']]
        if tuple(key) in incomplete:
            row['status'] = 'incomplete'
        matches = by_case.get(tuple(key), [])
        row['checks'] = matches
        for index in matches:
            trace = outcomes[index]
            for f in trace['inputs'].get('filters', []):
                f['shared_fields'] = sorted(set(f['when'] or {}) & set(row['reader_fields'])) if isinstance(f['when'],dict) else []
        linked = {}
        for index in matches:
            for rule in outcomes[index]['inputs'].get('filters', []):
                for name, refs in rule.get('condition_refs',{}).items():
                    linked.setdefault(name,set()).update((rule['reader'],ref) for ref in refs)
        row['unlinked_conditions'] = {name:count-len(linked.get(name,()))
                                      for name,count in row['candidate_counts'].items()
                                      if count>len(linked.get(name,()))}
        if row['status'] != 'pending':
            continue
        statuses = {outcomes[i]['status'] for i in matches}
        if len(matches) != (4 if row['kind']=='transfers' else 1) or 'unknown' in statuses:
            row['status'] = 'incomplete'
        elif 'blocked' in statuses:
            row['status'] = 'blocked'
        else:
            row['status'] = 'traced'
    plan['dispositions'] = [[r['kind'],r['id'],r['variant'],r['status']] for r in plan['followup']]
    plan['summary'] = dict(Counter(x['status'] for x in plan['followup']))

    limits = []
    readers = plan['readers']
    for row in plan['followup']:
        traces = [outcomes[i] for i in row['checks']]
        if any(t.get('retained_unassigned') for t in traces):
            row['risk'] = 'retained_unassigned'
        if row['status'] in ('excluded','traced'):
            continue
        reasons = [n['reason'] for t in traces for n in t['unknown']+t['findings']]
        reasons += [error for v in plan.get('variants',[]) if v['key']==[row['kind'],row['id'],row['variant']]
                    for error in v['errors']]
        if not reasons:
            reasons = [row.get('reason') or ('Сверить сохранённую запись с условиями отбора после перезапуска'
                       if row.get('guard_fields') else 'Установить последствия выхода и источник нового назначения')]
        # Index into readers instead of copying every same-name hit per handler.
        candidates = {}
        for field in row['unlinked_conditions']:
            linked = {ref for t in traces for f in t['inputs'].get('filters',[])
                      for ref in f.get('condition_refs',{}).get(field,[])}
            for i, reader in enumerate(readers[field]):
                if reader['condition'] and reader['ref'] not in linked:
                    candidates[field] = i
                    break
        limits.append(dict(first_candidates=candidates, key=[row['kind'],row['id'],row['variant']], risk=row.get('risk'),
                           status=row['status'], fields=row.get('guard_fields',[]), reasons=reasons))
    limits.sort(key=lambda r:r['risk']!='retained_unassigned')
    plan['limits'] = limits
