"""Small in-memory fixture for interruption and selection checks."""


def persist(started, complete, denied, ticket='sample'):
    try:
        if denied:
            raise ValueError()
        raise TimeoutError()
    except TimeoutError:
        return dict(ticket=ticket, worker=None, started=started, complete=complete, phase='waiting')
    except ValueError:
        return dict(ticket=ticket, worker=None, started=started, complete=complete, phase='rejected')


def select(record, repair):
    if not record['started']:
        return 'first'
    if record.get('complete'):
        return 'review'
    if repair and record['phase'] in ('waiting', 'rejected'):
        return 'replace'
    return None
