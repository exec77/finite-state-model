"""Cross-check explicit semantic annotations against reachable model edges."""
from collections import defaultdict
from pathlib import Path
import runpy

WINDOWS = {'before_send': 'absent', 'after_send': 'unknown',
           'after_effect': 'unknown', 'after_receipt': 'confirmed'}
ACTIONS = {'absent': {'send'}, 'unknown': {'reconcile', 'idempotent'},
           'confirmed': {'apply'}, 'exception': {'assign'}}


def review(model, paths, active, evidence, preflight=None):
    spec = model.get('boundaries', {})
    replay = runpy.run_path(str(Path(__file__).with_name('replay.py')))
    def name(row):
        return ' / '.join(filter(None, [row['id'], row.get('variant')]))
    states, edges = model['states'], model['edges']
    missing, findings, checks, continuations = [], [], [], []
    cuts = set(model.get('exclude_future', {}))
    def note(bag, label, text, s=None):
        bag.append(dict(case=label, reason=text, state=s, prefix=paths.get(s)))
    if preflight:
        if len(preflight['gaps'])>30:
            note(missing,'охват','Всего пробелов '+str(len(preflight['gaps']))+' · см. preflight.gaps')
        for gap in preflight['gaps'][:30]:
            note(missing, 'охват', gap)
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

    def unverified(kind, row):
        return preflight and [kind, row['id'], row.get('variant', '')] in preflight['incomplete']

    def record_result(kind, item, row, label, s, inputs, actions, before, detail):
        owner, wake = states[s].get('owner'), states[s].get('wake')
        if not owner or not wake:
            note(missing, label, 'не установлен владелец или источник продолжения', s)
        if row.get('continuity') is not None and row.get('independent_wake') is not True:
            note(missing, label, 'не подтверждено самостоятельное пробуждение после перезапуска', s)
        if row.get('independent_wake') is False:
            note(missing, label, 'нужен контроль без соседней работы', s)
        debt = row.get('debt')
        if debt and debt not in states[s]['owed'] + states[s].get('background', []):
            note(findings, label, 'утрачена обязанность '+debt, s)
        for action in actions:
            if set(action.get('path') or []) & cuts:
                note(missing, label, 'продолжение исключено из условного расчёта', s)
        if row.get('permanent') and row['path'][-1] in cuts:
            note(missing, label, 'постоянный отказ попал в исключения · проверить класс', s)
        if preflight:
            key = [kind,item['id'],item.get('variant','')]
            window = label.rsplit(' / ',1)[-1] if kind=='transfers' else 'entry'
            for variant in preflight.get('variants',[]):
                if variant['key']!=key or window not in variant['expected_actions']:
                    continue
                expected = variant['expected_actions'][window]
                if (not isinstance(expected,dict) or not expected.get('recipient') or not expected.get('operation')
                        or not any(a.get('accepted') is True and all(a.get(k)==v for k,v in expected.items())
                                   for a in actions)):
                    note(missing,label,'не подтверждено ожидаемое продолжение и адресат',s)
        blocked = len(findings)>before[1]
        uncertain = len(missing)>before[0] or unverified(kind,item)
        status = 'unknown' if uncertain else 'blocked' if blocked else 'traced'
        prefix = paths[row['start']] + row['path']
        delivery = ', '.join(str(a['operation'])+' → '+str(a['recipient']) for a in actions)
        detail += ' · источник запуска — '+str(wake)+' · '+(delivery or 'нет прослеженного действия')
        continuations.append(dict(key=[kind,item['id'],item.get('variant','')], case=label,
            state=s, prefix=prefix, owner=owner, wake=wake, inputs=inputs, actions=actions,
            branch=row['path'], independent_wake=row.get('independent_wake'),
            window=label.rsplit(' / ',1)[-1] if kind=='transfers' else 'entry',
            status=status, findings=findings[before[1]:], unknown=missing[before[0]:],
            detail=' → '.join(prefix)+' · '+s+' · '+str(owner)+' · '+detail))

    def restart(label, row, status, incomplete, item):
        before = len(missing),len(findings)
        decisions, actions = [], []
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
        retained = False
        control = row.get('continuity')
        if control is not None:
            identity, worker = control.get('identity'), control.get('worker')
            prior = control.get('prior')
            if (not identity or not worker or identity == worker or identity not in record
                    or worker not in record or prior in (None,'') or not row.get('debt')):
                note(missing, label, 'нужны прежний ID, поля записи, исполнитель и долг', s)
            else:
                retained = (type(prior) is type(record[identity]) and prior == record[identity]
                            and record[worker] in (None,''))
        matched, uncertain = [], False
        for rule in rules:
            tag = label+' / '+rule['id']
            refs(rule, tag)
            fields = rule.get('when')
            decision = dict(id=rule['id'], refs=rule.get('refs'), reader=rule.get('reader') or rule.get('refs'),
                            when=fields, outcome='unknown')
            decisions.append(decision)
            if control is not None and not rule.get('reader'):
                note(missing, tag, 'не назван читатель записи', s)
            if rule.get('require_condition') and not preflight:
                note(missing, tag, 'нет описи для сверки условия', s)
            if preflight and isinstance(fields,dict):
                hits = {}
                for field in fields:
                    for candidate in preflight['readers'].get(field, []):
                        if not candidate['condition'] or candidate['symbol'] != rule.get('reader'):
                            continue
                        file, line, _ = candidate['ref'].rsplit(':',2)
                        for ref in rule.get('refs', []):
                            path, lo, hi = ref.rsplit(':',2)
                            if path == file and int(lo) <= int(line) <= int(hi):
                                hits.setdefault(field,[]).append(candidate['ref'])
                                break
                decision['condition_refs'] = hits
                if rule.get('require_condition') and (not fields or set(hits)!=set(fields)):
                    note(missing, tag, 'условие не совпало с читателем и диапазоном описи', s)
            if not isinstance(fields, dict) or any(not isinstance(v, list) or not v for v in fields.values()):
                note(missing, tag, 'условие не представлено', s)
                uncertain = True
                continue
            if any(k not in record for k in fields):
                note(missing, tag, 'не все поля известны', s)
                uncertain = True
                continue
            failed = [k for k,values in fields.items()
                      if not any(type(record[k]) is type(v) and record[k] == v for v in values)]
            if failed:
                decision.update(outcome='rejected', fields=failed)
                continue
            decision['outcome'] = 'selected'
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
                actions.append(dict(path=chain,operation=last.get('operation'),actor=last['actor'],
                                    recipient=rule.get('recipient'),accepted=last.get('handoff')))
                if last.get('handoff') is not True or not rule.get('recipient'):
                    note(missing, tag, 'не установлена приёмка', s)
                if last.get('operation') != action:
                    note(missing, tag, 'конец пути не подтверждает действие', s)
                if last['dst'] == s and action == 'assign':
                    note(missing, tag, 'новое назначение не отличается от прежнего', s)
        if retained and not matched and not uncertain:
            note(missing if incomplete else findings, label, 'прежний ID без исполнителя и нового назначения', s)
        if len(matched) > 1:
            note(missing, label, 'сверить пересечение фильтров, порядок и дубли', s)
        if not matched and not uncertain:
            # Missing filters cannot establish that all real recovery paths reject the record.
            note(missing if incomplete else findings, label, 'запись пропущена всеми указанными фильтрами', s)
        checks.append(dict(case=label, state=s, status=status, matched=matched))
        titles = {'rejected':'отклонил', 'selected':'выбрал', 'unknown':'не установлено'}
        detail = ', '.join(x['id']+' '+titles[x['outcome']]+
                           (' по полям '+', '.join(x['fields']) if x.get('fields') else '') for x in decisions)
        record_result('exceptions' if status=='exception' else 'transfers', item, row, label, s,
                      dict(record=record, filters=decisions, refs=row.get('refs')),actions,before,detail)
        continuations[-1]['retained_unassigned'] = retained and not matched and not uncertain

    for op in spec.get('transfers', []):
        windows = op['windows']
        for point, status in WINDOWS.items():
            label = name(op)+' / '+point
            if point not in windows:
                note(missing, label, 'не разобран обрыв')
            else:
                restart(label, windows[point], status, unverified('transfers',op), op)
    for row in spec.get('exceptions', []):
        restart(name(row), row, 'exception', unverified('exceptions',row), row)

    for row in spec.get('merges', []):
        label = name(row)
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
        if preflight or 'order' in row:
            result = replay['merged'](row, decision)
            if result is None:
                note(missing, label, 'не воспроизведён порядок слияния и передачи', s)
            elif result != assigned:
                note(missing, label, 'порядок даёт '+str(sorted(result))+' · проверить фактическое назначение', s)
        if assigned != expected and row.get('scope'):
            note(missing if unverified('merges', row) else findings, label, 'расхождение после объединения · лишние '+str(sorted(assigned-expected))+
                 ' · потеряны '+str(sorted(expected-assigned)), s)
        checks.append(dict(case=label, sources={k:sorted(v) for k,v in sources.items()},
                           withdrawn=sorted(withdrawn), assigned=sorted(assigned), expected=sorted(expected)))

    for row in spec.get('reviews', []):
        label = name(row)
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
        if row.get('versions') is not None:
            versions = row['versions']
            if (len(versions)!=len(seq) or len(set(versions))!=len(seq)
                    or not row.get('repeat_basis') or any(
                    row.get('answers',{}).get(k,{}).get('version')!=v
                    for k,v in zip(row['path'], versions[1:]))):
                concrete = False
                note(missing,label,'не обоснованы свежие ответы или повторяемость на следующей версии',seq[0])
        if concrete and not unverified('reviews',row) and seq[0] == seq[-1]:
            note(findings, label, 'допустимый по разметке цикл '+str(row['path'])+
                 ' · открыты повторно '+str(sorted(reopened)), seq[0])
        elif not decreases and seq[0] != seq[-1]:
            note(missing, label, 'повторяемость не установлена', seq[0])
        checks.append(dict(case=label, states=seq, reopened=sorted(reopened), decreasing=decreases))
    for row in spec.get('history', []):
        label = name(row)
        refs(row, label)
        reads, detail = replay['history'](row)
        checks.append(dict(case=label, reads=reads, detail=detail))
        if not reads:
            note(missing, label, 'нет чтения истории')
        for read in reads:
            if read['selected'] is None or read['expected'] is None:
                note(missing, label, 'недостаточно записей или не задан ожидаемый номер')
            elif read['selected'] != read['expected']:
                note(findings, label, 'расхождение с предположением о выбранной записи · '+detail)

    for row in spec.get('artifacts', []):
        label = name(row)
        refs(row, label)
        seq = follow(row.get('start'), row.get('path'), label)
        if not seq:
            continue
        s = seq[-1]
        final = edges[row['path'][-1]]
        expected, observed = row.get('expected'), row.get('observed')
        version = states[s].get('delivery_versions', {}).get(row['id'])
        verified = bool(version and version == row.get('version') == states[s].get('version'))
        if not verified:
            note(missing, label, 'не подтверждена версия части у адресата', s)
        if not row.get('recipient') or final.get('handoff') is not True:
            note(missing, label, 'не подтверждено получение', s)
        if row.get('recovery') not in ('used','bypassed','not_applicable') or not row.get('basis'):
            note(missing, label, 'не разобрана ветвь восстановления', s)
        if not expected or not observed:
            note(missing, label, 'не установлено содержимое или требование', s)
        elif expected != observed:
            confirmed = verified and row.get('recipient') and final.get('handoff') is True and row.get('basis')
            note(findings if confirmed else missing, label, 'содержимое расходится с назначением', s)
        checks.append(dict(case=label, detail=f"{expected} → {observed} · {row.get('recovery')}"))

    for row in spec.get('retries', []):
        before = len(missing),len(findings)
        actions = []
        label = name(row)
        refs(row, label)
        seq = follow(row.get('start'), row.get('path'), label)
        if not seq:
            continue
        s = seq[-1]
        failures = [edges[k].get('failure') for k in row['path'] if edges[k].get('failure')]
        stable = len(failures) >= 2 and failures[-1] == failures[-2] and row.get('stable')
        if not stable:
            note(missing, label, 'не показан одинаковый отказ до устойчивого класса', s)
        outcome = row.get('outcome','refused')
        if outcome not in ('refused','pending'):
            note(missing, label, 'не различены ожидание квитанции и отказ', s)
        if row.get('available') is not True:
            note(missing, label, 'нет контроля после восстановления условий', s)
        elif row.get('permitted') is not True:
            note(missing, label, 'разрешение на новую попытку не подтверждено', s)
        elif row.get('repeat_safe') is False and outcome!='pending':
            note(missing, label, 'повтор небезопасен · нужна сверка эффекта', s)
        elif stable:
            chain = row.get('next', [])
            if not chain:
                if not any(k in active and e['src']==s for k,e in edges.items()):
                    note(findings, label, 'после восстановления нет выхода', s)
                else:
                    note(missing, label, 'не прослежен новый запрос после восстановления', s)
            elif follow(s, chain, label):
                last = edges[chain[-1]]
                actions.append(dict(path=chain,operation=last.get('operation'),actor=last['actor'],
                                    recipient=row.get('recipient'),accepted=last.get('handoff')))
                if outcome=='pending':
                    if last.get('operation')!='reconcile' or last.get('handoff') is not True or not row.get('recipient'):
                        note(missing, label, 'ожидание квитанции требует сверки эффекта', s)
                elif last['dst']==s and last.get('operation')=='reread':
                    note(findings, label, 'повторное чтение с возвратом в то же состояние', s)
                elif last.get('operation') not in ('assign','send') or last.get('handoff') is not True or not row.get('recipient'):
                    note(missing, label, 'нет подтверждённого нового назначения', s)
                if last['dst']==s and last.get('operation') in ('assign','send'):
                    note(missing, label, 'не различены новая попытка и старое состояние', s)
        record_result('retries',row,row,label,s,dict(record=row.get('record'),outcome=outcome,failures=failures,available=row.get('available'),
                      permitted=row.get('permitted'),repeat_safe=row.get('repeat_safe'),refs=row.get('refs')),
                      actions,before,str(failures)+' · '+str([a['operation'] for a in actions]))
        checks.append(dict(case=label, state=s, detail=str(failures)+' → '+s))

    if not checks:
        note(missing, 'область', 'нет проверяемых случаев')
    return dict(checks=checks, findings=findings, unknown=missing, continuations=continuations)
