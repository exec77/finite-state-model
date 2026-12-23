"""Cross-check independently specified route samples against annotated branches."""
import hashlib
import json
from pathlib import Path


def same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def check(model, actual, seen, gaps, incomplete, root=None, active=None, reachable=None):
    results, used, declared = [], {}, set()
    edges = model.get('edges', {})
    for req in model.get('required_cases', []):
        kind, ident = req['kind'], req['id']
        variants = req.get('variants', [])
        if not variants or not req.get('refs'):
            gaps.append(ident+' · неполная опись вариантов')
        for extra in set(req.get('samples', {}))-set(variants):
            gaps.append(ident+' / '+extra+' · пример вне перечня вариантов')
        for variant in variants:
            key = kind, ident, variant
            label = ' / '.join(filter(None,key))
            errors = []
            result = dict(key=list(key), errors=errors, paths={}, expected_actions={})
            results.append(result)
            if key in declared:
                errors.append('повтор в описи')
            declared.add(key)
            if key not in seen:
                errors.append('вариант вне плана')
            elif len(actual.get(key, [])) != 1:
                result['status'] = 'no_trace'
            else:
                row = actual[key][0]
                sample = req.get('samples', {}).get(variant, {})
                for filename, digest in req.get('config', {}).items():
                    if root is None:
                        errors.append('срез конфигурации не проверен · '+filename)
                        continue
                    base = Path(root).resolve()
                    path = (base/filename).resolve()
                    if (Path(filename).is_absolute() or base not in path.parents or not path.is_file()
                            or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
                        errors.append('нет файла указанной версии · '+filename)
                if kind == 'transfers':
                    windows = ('before_send','after_send','after_effect','after_receipt')
                    pairs = [(w,row.get('windows',{}).get(w,{}),sample.get(w,{})) for w in windows]
                else:
                    pairs = [('entry',row,sample)]
                for window, case, expected in pairs:
                    def miss(text):
                        errors.append(window+' · '+text)
                    path = case.get('path', [])
                    result['paths'][window] = path
                    if not expected or not path or path != expected.get('path'):
                        miss('нет отдельного примера или расходится порядок рёбер')
                        continue
                    start = case.get('start')
                    if reachable is not None and start not in reachable:
                        miss('недостижимый вход')
                    for edge in path:
                        e = edges.get(edge,{})
                        if (not e.get('cases') or e.get('src') != start
                                or (active is not None and edge not in active)):
                            miss('не подтверждён переход '+edge)
                            break
                        start = e['dst']
                    for edge, facts in expected.get('steps',{}).items():
                        if edge not in path or not facts or any(
                                f not in edges.get(edge,{}) or not same(edges[edge][f],v)
                                for f,v in facts.items()):
                            miss('не совпали признаки шага '+edge)
                    if 'continuation' in expected:
                        result['expected_actions'][window] = expected['continuation']
                    record = expected.get('record',{})
                    if kind in ('exceptions','transfers') and not record:
                        miss('нет снимка контрольных полей')
                    for field,value in record.items():
                        if field not in case.get('record',{}) or not same(case['record'][field],value):
                            miss('другая сохранённая запись · '+field)
                    if kind == 'retries':
                        failures = [edges.get(e,{}).get('failure') for e in path if edges.get(e,{}).get('failure')]
                        if not expected.get('failures') or not same(failures,expected['failures']):
                            miss('подменён или не задан класс отказов')
                    if kind not in ('exceptions','transfers','retries'):
                        continue
                    signature = kind, tuple(path)
                    previous = used.get(signature)
                    if previous and previous != (key,window):
                        miss('повторно использован путь '+str(previous))
                        incomplete.add(previous[0])
                        gaps.append(' / '.join(previous[0])+' · путь совпал с '+label)
                    used[signature] = key,window
            if errors:
                incomplete.add(key)
                gaps.extend(label+' · '+reason for reason in errors)
    for result in results:
        if tuple(result['key']) in incomplete:
            result['status']='incomplete'
        else:
            result.setdefault('status','matched' if active is not None else 'pending_graph')
    return results
