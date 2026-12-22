"""Small, explicit data replays. No project imports, expression evaluation or calls."""


def history(row):
    """Integer cursor, complete entries, ascending order and exclusive upper bound."""
    cursor = row['initial']
    entries, reads, trace = {}, [], []
    if type(cursor) is not int:
        raise ValueError('Нужен целочисленный счётчик')
    for step in row['steps']:
        op = step['op']
        if op == 'write':
            key = step.get('key', cursor)
            if type(key) is not int or type(step['complete']) is not bool:
                raise ValueError('Нужны номер записи и признак полноты')
            entries[key] = step['complete']
            trace.append(f'запись {key} ({entries[key]})')
        elif op == 'advance':
            if type(step['by']) is not int:
                raise ValueError('Нужно целое приращение')
            cursor += step['by']
            trace.append(f'счётчик {cursor}')
        elif op == 'read':
            index = step['index']
            if any(type(n) is not int for n in (step['lower'],step.get('offset',0),index)):
                raise ValueError('Неверные границы чтения')
            stop = cursor + step.get('offset',0)
            available = sorted(k for k, complete in entries.items() if complete and step['lower'] <= k < stop)
            selected = available[index] if -len(available) <= index < len(available) else None
            reads.append(dict(cursor=cursor, stop=stop, available=available, index=index,
                              selected=selected, expected=step.get('expected')))
            trace.append(f'чтение {available} [{index}] → {selected}')
        else:
            raise ValueError('Неизвестный шаг истории '+op)
    return reads, ' → '.join(trace)


def merged(row, decision):
    groups = {item['id']:set(item['required']) for item in row['sources']}
    result, used = set(), set()
    order = row.get('order', [])
    if not order or order[-1] != 'deliver' or order.count('deliver') != 1 or order.count('decide') != 1:
        return None
    for step in order[:-1]:
        if step == 'decide':
            result |= set(decision.get('opened', [])) | set(decision.get('repair', []))
            result -= set(decision.get('confirmed', [])) | set(decision.get('withdrawn', []))
        elif step in groups and step not in used:
            used.add(step)
            result.update(groups[step])
        else:
            return None
    return result if used == groups.keys() else None
