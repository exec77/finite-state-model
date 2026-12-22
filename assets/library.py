"""Offline teaching functions for a library reservation. No external actions."""


def select_previous(complete, advance_first):
    cursor = 12
    records = {10: True, 11: complete}
    records[cursor] = True
    if advance_first:
        cursor += 1
    available = [n for n in range(10, cursor) if records.get(n)]
    return available[-2] if len(available) > 1 else None


def review(books, recall, late_merge):
    if late_merge:
        return (set() - recall) | books
    return books - recall


def renew(started, repair):
    try:
        raise TimeoutError()
    except TimeoutError:
        record = dict(phase='waiting', started=started)
    try:
        return record, 'renew' if repair or not record['started'] else None
    except KeyError:
        return record, 'validate'


def instruction(verified):
    return 'collect' if verified else 'return'


def resume(available, allowed, retry):
    if available and allowed:
        return 'assign' if retry else 'reread'
    return 'wait'
