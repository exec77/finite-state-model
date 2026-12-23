"""Teaching contract: the reader receives a catalogue and an index together.
Both must refer to the current edition. Only preparation is authorised here.
"""

def store():
    return dict(started=True, complete=False, slots=[None], digest='kept')


def restore(row, verified):
    values = set(verified) | {v for v in row['slots'] if v}
    return 'accept' if len(values) >= 2 else 'request'


def select(row):
    if not row['started']:
        return 'first'
    if row['complete']:
        return 'review'
    return 'repair'


def accept(job):
    return job == 'repair'


def heartbeat(saved):
    return accept(select(saved))
