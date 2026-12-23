"""Compare an independently prepared checklist with annotations before graph analysis."""
from collections import defaultdict
import argparse
import runpy
import json
from pathlib import Path

KINDS = ('exceptions', 'transfers', 'merges', 'reviews', 'history', 'artifacts', 'retries')


def handler_plan(rows):
    return [dict(kind='exceptions', id=r['ref']+'#'+r['point'], refs=[r['ref']],
                 filters=[], record={})
            for r in rows if r['point'].startswith('ExceptHandler@')]


def check_plan(model, independent=None, root=None, active=None, reachable=None):
    source = independent if isinstance(independent,dict) else {}
    if source:
        independent = source['inventory']
    spec = model.get('boundaries', {})
    expected = model.get('audit_plan', [])
    actual = defaultdict(list)
    gaps, excluded, seen, incomplete = [], [], set(), set()
    for kind in sorted(spec.keys()-set(KINDS)):
        gaps.append('Неизвестный раздел разметки · '+kind)
    for kind in KINDS:
        for case in spec.get(kind, []):
            actual[kind, case['id'], case.get('variant', '')].append(case)
    handlers = handler_plan(model.get('inventory', []) if independent is None else independent)
    if independent is not None:
        def point(r):
            return r['ref'], r['symbol'], r['point']
        raw = {point(r) for r in independent}
        linked = {point(r) for r in model.get('inventory', [])}
        if raw-linked:
            gaps.append('Без точного совпадения ключа с разметкой · '+str(len(raw-linked)))
    for entry in expected:
        kind = entry['kind']
        key = (kind, entry['id'], entry.get('variant', ''))
        label = ' / '.join(filter(None, key))
        def gap(reason):
            incomplete.add(key)
            gaps.append(label+' · '+reason)
        if key in seen or kind not in KINDS:
            raise ValueError('Повтор или неизвестный класс '+label)
        seen.add(key)
        if not entry.get('refs'):
            gap('нет привязки плана к коду')
        if 'open' in entry:
            if (not isinstance(entry['open'], str) or not entry['open'].strip()
                    or entry.get('exclude') or actual.get(key)):
                gap('открытая граница не определена или противоречит разметке')
            else:
                gaps.append(label+' · открытая граница · '+entry['open'])
            continue
        if entry.get('exclude') is True:
            if not str(entry.get('basis') or '').strip() or not entry.get('refs') or actual.get(key):
                gap('исключение без основания или конфликт с разметкой')
            else:
                excluded.append(label)
            continue
        if len(actual.get(key, [])) != 1:
            gap('нет однозначной разметки')
            continue
        row = actual[key][0]
        if kind in ('exceptions','transfers'):
            if kind == 'exceptions' and not entry.get('record'):
                gap('не заданы контрольные поля записи')
            cases = {'exception': row} if kind == 'exceptions' else row.get('windows', {})
            for point, case in cases.items():
                target = entry.get('filters', [])
                if isinstance(target, dict):
                    target = target.get(point, [])
                if not target:
                    gap('не указан состав фильтров · '+point)
                filters = [item['id'] for item in case.get('filters', [])]
                if len(filters) != len(set(filters)) or set(filters) != set(target):
                    gap('расхождение фильтров '+point+' '+str(sorted(set(filters)^set(target))))
                record = case.get('record', {})
                for field in entry.get('absent_fields', []):
                    if field in record:
                        gap('ожидалось отсутствие поля '+field)
                for field, value in entry.get('record', {}).items():
                    if field not in record or type(record[field]) != type(value) or record[field] != value:
                        gap('не воспроизведено поле '+field)
            if kind == 'transfers':
                for window in ('before_send','after_send','after_effect','after_receipt'):
                    if window not in row.get('windows', {}):
                        gap('нет '+window)
        if kind == 'merges':
            sources = {x['id']:x['required'] for x in row.get('sources', [])}
            if not entry.get('sources') or set(sources) != set(entry['sources']) or len(sources) != len(row['sources']):
                gap('не совпадают источники')
            for name in entry.get('absent', []):
                if sources.get(name) != []:
                    gap('нужен контроль без '+name)
    for req in model.get('required_cases', []):
        if req['kind'] not in KINDS:
            gaps.append(req['id']+' · неизвестный вид проверки')
    variants = runpy.run_path(str(Path(__file__).with_name('variants.py')))['check'](
        model, actual, seen, gaps, incomplete, root, active, reachable)
    pairs = {(kind, ident) for kind,ident,_ in seen}
    for kind, ident, variant in sorted(seen):
        if kind == 'transfers' and (kind,ident,variant) in actual and ('retries',ident,variant) not in seen:
            gaps.append(ident+' / '+variant+' · нет проверки повторного отказа')
    for entry in handlers:
        if ('exceptions',entry['id']) not in pairs:
            gaps.append(entry['id']+' · обработчик вне плана')
    for part in model.get('required_parts', []):
        if ('artifacts',part) not in pairs:
            gaps.append(part+' · нет проверки содержимого')
    for key in sorted(actual.keys()-seen):
        incomplete.add(key)
        gaps.append(' / '.join(filter(None,key))+' · разметка вне плана')
    if not expected:
        gaps.append('нет независимого перечня проверок')
    followup = runpy.run_path(str(Path(__file__).with_name('followup.py')))
    cases = followup['outline'](model, handlers, source)
    return dict(variants=variants, followup=cases, readers=source.get('readers',{}), planned=len(expected), handlers=len(handlers), excluded=excluded,
                incomplete=[list(k) for k in sorted(incomplete)], gaps=gaps)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--scan', action='append', help='Independent inventory or dependency scan')
    args = parser.parse_args()
    source = runpy.run_path(str(Path(__file__).with_name('followup.py')))['load_scans'](args.scan)
    models = json.loads(args.model.read_text(encoding='utf8'))
    print(json.dumps([check_plan(m, source, args.root) for m in models], ensure_ascii=False, indent=2))
