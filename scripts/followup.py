"""Keep independent warning identities through triage and graph verification."""
from collections import Counter
import json
from pathlib import Path


def load_scans(files):
    """Prefix paths from nested scan roots and deduplicate exact keys."""
    if not files:
        return None
    points, signals, readers = {}, {}, {}
    for arg in files:
        prefix, sep, path = str(arg).partition('=')
        if not sep:
            prefix, path = '', prefix
        if prefix and (Path(prefix).is_absolute() or '..' in Path(prefix).parts):
            raise ValueError('Нужен относительный префикс')
        prefix = prefix.rstrip('/')+'/' if prefix else ''
        raw = json.loads(Path(path).read_text(encoding='utf8'))
        rows = raw['inventory'] if isinstance(raw,dict) else raw
        for row in rows:
            key = prefix+row['ref'],row['symbol'],row['point']
            points[key] = dict(zip(('ref','symbol','point'),key))
        hints = raw.get('signals', {}) if isinstance(raw,dict) else {}
        for key, row in hints.get('handlers', {}).items():
            signals[prefix+key] = dict(symbol=row['symbol'],
                fields={k:[prefix+x for x in refs] for k,refs in row['fields'].items()},
                calls=[prefix+x for x in row['calls']],
                exits=[[prefix+x,kind] for x,kind in row['exits']])
        for key, group in hints.get('readers', {}).items():
            for r in group:
                readers.setdefault(key,{})[prefix+r['ref'],r['symbol'],r['condition']] = dict(r,ref=prefix+r['ref'])
        del rows, raw
    return dict(inventory=list(points.values()), handlers=signals,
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
    for row in cases:
        fields = row.get('hints',{}).get('fields',{})
        row['reader_fields'] = sorted(set(fields) & source.get('readers',{}).keys())
    def priority(row):
        return (not bool(row['reader_fields']), row.get('priority')!='write', row['id'])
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
