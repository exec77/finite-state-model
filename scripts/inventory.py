"""Generate a review draft from explicitly selected Python files, without importing them."""
import ast
import json
import argparse
from pathlib import Path
from collections import Counter

CLASSES = {'trace_limit', 'excluded', 'impossible', 'other_evidence',
           'conditional', 'unknown', 'mismatch'}
KINDS = {
    'If': ('body', 'else'), 'IfExp': ('body', 'else'), 'While': ('body', 'exit'),
    'For': ('body', 'exit'), 'AsyncFor': ('body', 'exit'),
    'BoolOp': ('short', 'next'), 'ExceptHandler': ('handler',),
    'Return': ('return',), 'Raise': ('raise',), 'Yield': ('yield',),
    'YieldFrom': ('yield',), 'Continue': ('continue',), 'Break': ('break',),
    'FunctionDef': ('entry',), 'AsyncFunctionDef': ('entry',),
    'Call': ('call',), 'Assert': ('pass', 'fail'), 'Match': ('match', 'fallthrough')
}


def scan(root, files):
    rows = []
    for name in sorted(set(files)):
        path = (root/name).resolve()
        if root not in path.parents or path.suffix != '.py' or not path.is_file():
            raise ValueError(name)
        tree = ast.parse(path.read_bytes(), filename=name)

        def visit(node, scope):
            kind = type(node).__name__
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                scope = scope + [node.name]
            if kind in KINDS:
                ref = f'{path.relative_to(root)}:{node.lineno}:{node.lineno}'
                outcomes = list(KINDS[kind])
                if kind == 'BoolOp':
                    outcomes = [f'{i}.{side}' for i in range(len(node.values)-1) for side in outcomes]
                rows.append(dict(ref=ref, symbol='.'.join(scope) or '<module>',
                                 point=f'{kind}@{node.col_offset}', condition='',
                                 outcomes=outcomes, seen=[], links={}, category='unknown',
                                 applies='', basis='', effect='', next=''))
            for child in ast.iter_child_nodes(node):
                visit(child, scope)
        visit(tree, [])
    return rows


def review(rows, active, evidence):
    keys, linked, gaps, unmapped, categories = set(), set(), [], [], Counter()
    for row in rows:
        key = (row['ref'], row['symbol'], row['point'])
        if key in keys:
            raise ValueError(f'Повтор точки {key}')
        keys.add(key)
        evidence(row['ref'])
        names = set(row['outcomes'])
        seen = set(row['seen'])
        if not names or len(names) != len(row['outcomes']) or not seen <= names or not row['links'].keys() <= names:
            raise ValueError(f'Неверные исходы {key}')
        missing = sorted(names - seen)
        category = row.get('category', 'unknown')
        if category not in CLASSES:
            raise ValueError(f'Класс {key}')
        if missing:
            categories[category] += 1
            gaps.append(dict(point=key, missing=missing, category=category))
        for outcome in sorted(names):
            edges = row['links'].get(outcome, [])
            if not isinstance(edges, list) or not set(edges) <= active:
                raise ValueError(f'Нет активного ребра {key} {outcome}')
            linked.update(edges)
            if not edges and not (outcome in missing and category in ('excluded', 'impossible')):
                unmapped.append([*key, outcome])
    fields = ('condition', 'applies', 'basis', 'effect', 'next')
    incomplete = [r['ref'] for r in rows if any(not str(r.get(k) or '').strip() for k in fields)]
    return dict(points=len(keys), gaps=gaps, categories=dict(categories),
                incomplete=incomplete, unmapped=unmapped, unlinked=sorted(active-linked),
                mismatch=any(r.get('category') == 'mismatch' for r in rows))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('files', nargs='+')
    args = parser.parse_args()
    print(json.dumps(scan(args.root.resolve(), args.files), ensure_ascii=False, indent=2))
