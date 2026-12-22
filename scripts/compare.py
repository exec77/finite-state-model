"""Compare two local analysis.json files with matching model titles and stable IDs."""
from pathlib import Path
import argparse
import json


def compare(before, after):
    old, new = set(before['reachable']), set(after['reachable'])
    lost = new - set(after['can'])
    result = dict(added=sorted(new-old), removed=sorted(old-new),
                  added_edges=sorted(set(after['active'])-set(before['active'])),
                  new_without_path=sorted(lost-(old-set(before['can']))),
                  lost_must=sorted((set(before['must']) & new)-set(after['must'])))
    result['removed_edges'] = sorted(set(before['active']) - set(after['active']))
    common = old & new

    def differences(left, right, prefix=''):
        for field in ('unsafe', 'issues', 'unknown'):
            if field in left and field in right:
                a, b = set(left[field]), set(right[field])
                result[prefix+'added_'+field] = sorted(b-a)
                result[prefix+'resolved_'+field] = sorted(a-b)
        if 'drained' in left and 'drained' in right:
            a, b = set(left['drained']), set(right['drained'])
            result[prefix+'lost_drained'] = sorted((a-b) & common)
            result[prefix+'gained_drained'] = sorted((b-a) & common)
        missing = sorted(k for k in ('unsafe','issues','drained') if (k in left) != (k in right))
        if missing:
            result[prefix+'not_comparable'] = missing

    differences(before, after)
    old_check, new_check = before.get('boundaries'), after.get('boundaries')
    if old_check and new_check:
        for field in ('findings', 'unknown'):
            def values(check):
                return {json.dumps(row, ensure_ascii=False, sort_keys=True)
                        for row in check[field]}
            a, b = values(old_check), values(new_check)
            result['added_boundary_'+field] = [json.loads(v) for v in sorted(b-a)]
            result['resolved_boundary_'+field] = [json.loads(v) for v in sorted(a-b)]
    elif bool(old_check) != bool(new_check):
        result['boundaries_not_comparable'] = True
    def ledger(data):
        rows = (data.get('preflight') or {}).get('dispositions')
        if rows is not None:
            return {tuple(row[:3]):row[3] for row in rows}
    previous, current = ledger(before), ledger(after)
    if previous is not None and current is not None:
        result['followup_changes'] = [dict(key=list(k),before=previous.get(k),after=current.get(k))
            for k in sorted(previous.keys() | current.keys()) if previous.get(k)!=current.get(k)]
    elif (previous is None) != (current is None):
        result['followup_not_comparable'] = True
    left, right = before.get('suffix'), after.get('suffix')
    if left and right:
        differences(left, right, 'conditional_')
        result['lost_conditional'] = sorted((set(left['must']) - set(right['must'])) & common)
        result['gained_conditional'] = sorted((set(right['must']) - set(left['must'])) & common)
        if before['model'].get('exclude_future') != after['model'].get('exclude_future'):
            result['changed_assumptions'] = True
    elif bool(left) != bool(right):
        result['conditional_not_comparable'] = ['suffix']
    result['paths'] = {s: after['witness'][s] for s in result['new_without_path']}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    args = parser.parse_args()
    def read(path):
        return {d['model']['title']: d for d in json.loads(path.read_text(encoding='utf8'))}
    first, second = read(args.before), read(args.after)
    if first.keys() != second.keys():
        parser.error('Разные наборы моделей')
    print(json.dumps({k: compare(v, second[k]) for k,v in first.items()}, ensure_ascii=False, indent=2))
