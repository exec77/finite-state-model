"""Finite teaching fixture. All effects are in-memory tokens."""
def recover(record, repair):
    if record['phase'] == 'queued':
        return 'assign'
    if record['phase'] == 'held':
        return 'send' if repair else None
    if record['phase'] == 'pending':
        return 'reconcile' if repair else 'send'
    if record['phase'] == 'received':
        return 'apply'
    if repair and record['phase'] == 'error' and record['approved']:
        return 'assign'
    return None


def inspect_parcel(length, width):
    return {name for name, size in [('length', length), ('width', width)] if size > 10}


def recipient(early, prior, current, withdrawn, repair):
    merged = early | prior | (current - withdrawn)
    return merged - withdrawn if repair else merged
