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
    if before.get('suffix') and after.get('suffix'):
        result['lost_conditional'] = sorted((set(before['suffix']['must']) & new)-set(after['suffix']['must']))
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
