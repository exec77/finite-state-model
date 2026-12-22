"""Cross-check explicit semantic annotations against reachable model edges."""
from collections import defaultdict

WINDOWS = {'before_send': 'absent', 'after_send': 'unknown',
           'after_effect': 'unknown', 'after_receipt': 'confirmed'}
ACTIONS = {'absent': {'send'}, 'unknown': {'reconcile', 'idempotent'},
           'confirmed': {'apply'}, 'exception': {'assign'}}


def review(model, paths, active, evidence):
    spec = model['boundaries']
    states, edges = model['states'], model['edges']
    missing, findings, checks = [], [], []
    def note(bag, label, text, s=None):
        bag.append(dict(case=label, reason=text, state=s, prefix=paths.get(s)))
    def refs(row, label):
        if not row.get('refs'):
            note(missing, label, 'нет ссылки на код')
        for ref in row.get('refs', []):
            evidence(ref)
    def follow(start, keys, label):
        if start not in paths or not isinstance(keys, list) or not keys:
            note(missing, label, 'нет достижимого начала или цепочки', start)
            return []
        seq = [start]
        for k in keys:
            if k not in active or edges[k]['src'] != seq[-1]:
                note(missing, label, 'разрыв на ребре '+k, seq[-1])
                return []
            seq.append(edges[k]['dst'])
        return seq

    def restart(label, row, status):
        refs(row, label)
        seq = follow(row.get('start'), row.get('path'), label)
        if not seq:
            return
        s = seq[-1]
        record = row.get('record')
        rules = row.get('filters')
        if not isinstance(record, dict) or not isinstance(rules, list) or not rules:
            note(missing, label, 'нужны сохранённая запись и фильтры', s)
            return
        if not row.get('scope'):
            note(missing, label, 'не обоснован охват фильтров', s)
        if not states[s].get('wake') or not states[s].get('owner'):
            note(findings, label, 'нет самостоятельного подхвата', s)
        matched, uncertain = [], False
        for rule in rules:
            tag = label+' / '+rule['id']
            refs(rule, tag)
            fields = rule.get('when')
            if not isinstance(fields, dict) or any(not isinstance(v, list) or not v for v in fields.values()):
                note(missing, tag, 'условие не представлено', s)
                uncertain = True
                continue
            if any(k not in record for k in fields):
                note(missing, tag, 'не все поля известны', s)
                uncertain = True
                continue
            if not all(any(type(record[k]) is type(v) and record[k] == v for v in values)
                       for k, values in fields.items()):
                continue
            matched.append(rule['id'])
            action = rule.get('action')
            if not action:
                note(missing, tag, 'не указано следующее действие', s)
            elif action not in ACTIONS[status]:
                note(findings, tag, 'нет безопасного продолжения для '+status, s)
            if action == 'idempotent' and not rule.get('basis'):
                note(missing, tag, 'не обоснована идемпотентность', s)
            chain = rule.get('path')
            if follow(s, chain, tag):
                last = edges[chain[-1]]
                if last.get('handoff') is not True or not rule.get('recipient'):
                    note(missing, tag, 'не установлена приёмка', s)
                if last.get('operation') != action:
                    note(missing, tag, 'конец пути не подтверждает действие', s)
                if last['dst'] == s and action == 'assign':
                    note(missing, tag, 'новое назначение не отличается от прежнего', s)
        if len(matched) > 1:
            note(missing, label, 'сверить пересечение фильтров, порядок и дубли', s)
        if not matched and not uncertain:
            note(findings, label, 'запись пропущена всеми указанными фильтрами', s)
        checks.append(dict(case=label, state=s, status=status, matched=matched))

    for op in spec.get('transfers', []):
        windows = op['windows']
        for point, status in WINDOWS.items():
            label = op['id']+' / '+point
            if point not in windows:
                note(missing, label, 'не разобран обрыв')
            else:
                restart(label, windows[point], status)
    for row in spec.get('exceptions', []):
        restart(row['id'], row, 'exception')

    for row in spec.get('merges', []):
        label = row['id']
        refs(row, label)
        seq = follow(row.get('start'), row.get('path'), label)
        if not seq:
            continue
        s = seq[-2]
        sources = defaultdict(set)
        if not row.get('scope'):
            note(missing, label, 'не обоснована полнота групп и области назначения', s)
        for group in row['sources']:
            refs(group, label+' / '+group['id'])
            for item in group['required']:
                sources[item].add(group['id'])
        decision = edges[row['path'][-1]].get('decision', {})
        if not sources or 'assigned' not in decision or 'withdrawn' not in decision:
            note(missing, label, 'нет истории, отзыва или назначения', s)
            continue
        withdrawn = set(decision['withdrawn'])
        required = (set(sources) | set(decision.get('repair', [])) | set(decision.get('opened', [])))
        expected = required - withdrawn - set(decision.get('confirmed', []))
        assigned = set(decision['assigned'])
        if edges[row['path'][-1]].get('handoff') is not True:
            note(missing, label, 'не подтверждено фактическое получение', s)
        if assigned != expected and row.get('scope'):
            note(findings, label, 'расхождение после объединения · лишние '+str(sorted(assigned-expected))+
                 ' · потеряны '+str(sorted(expected-assigned)), s)
        checks.append(dict(case=label, sources={k:sorted(v) for k,v in sources.items()},
                           withdrawn=sorted(withdrawn), assigned=sorted(assigned), expected=sorted(expected)))

    for row in spec.get('reviews', []):
        label = row['id']
        refs(row, label)
        seq = follow(row.get('start'), row.get('path'), label)
        if not seq:
            continue
        closed, reopened = set(), set()
        concrete = True
        for s, t, k in zip(seq, seq[1:], row['path']):
            answer = row.get('answers', {}).get(k, {})
            if edges[k].get('cases') is None or edges[k].get('handoff') is not True:
                concrete = False
                note(missing, label, 'не подтверждено условие или применение '+k, s)
            if answer.get('example') is None or not answer.get('basis') or answer.get('valid') is not True:
                concrete = False
                note(missing, label, 'не обоснован допустимый ответ '+k, s)
            a, b = set(states[s]['owed']), set(states[t]['owed'])
            if not (a-b) <= set(edges[k].get('settled', [])):
                note(missing, label, 'снятие долга не подтверждено '+k, s)
                concrete = False
            closed.update((a-b) & set(edges[k].get('settled', [])))
            reopened.update((b-a) & closed)
        values = [row.get('measure', {}).get(s) for s in seq]
        decreases = all(type(x) is int and x >= 0 for x in values) and all(
            a > b for a,b in zip(values, values[1:]))
        if not decreases:
            note(missing, label, 'нет строго убывающей натуральной меры на указанном пути', seq[0])
        if concrete and seq[0] == seq[-1]:
            note(findings, label, 'допустимый по разметке цикл '+str(row['path'])+
                 ' · открыты повторно '+str(sorted(reopened)), seq[0])
        elif not decreases and seq[0] != seq[-1]:
            note(missing, label, 'повторяемость не установлена', seq[0])
        checks.append(dict(case=label, states=seq, reopened=sorted(reopened), decreasing=decreases))
    if not checks:
        note(missing, 'область', 'нет проверяемых случаев')
    return dict(checks=checks, findings=findings, unknown=missing)
