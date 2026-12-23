"""One reader must receive a proof and an index for the same edition.
Both representations must show the approved title, 'Tides'.
"""


def save():
    try:
        raise TimeoutError()
    except TimeoutError:
        return dict(started=True, finished=False, cells=[None], checksum='saved')


def recover(row, known):
    return len(set(known) | set(filter(None, row['cells']))) >= 2


def select(row):
    if not row['started']:
        return 'take'
    if row['finished']:
        return 'release'
    return 'repair'


def editor(task):
    return task == 'repair'


def tick(stored):
    return editor(select(stored))
