"""Generate a review draft from explicitly selected Python files, without importing them."""
import ast
import json
import argparse
from pathlib import Path
from collections import Counter, defaultdict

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
    root = root.resolve()
    rows = []
    visited = set()
    for name in sorted(set(files)):
        path = (root/name).resolve()
        if root not in path.parents or path.suffix != '.py' or not path.is_file():
            raise ValueError(name)
        if path in visited:
            continue
        visited.add(path)
        tree = ast.parse(path.read_bytes(), filename=name)

        def visit(node, scope, location):
            kind = type(node).__name__
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                scope = scope + [node.name]
            if kind in KINDS:
                ref = f'{path.relative_to(root)}:{node.lineno}:{node.lineno}'
                outcomes = list(KINDS[kind])
                if kind == 'BoolOp':
                    outcomes = [f'{i}.{side}' for i in range(len(node.values)-1) for side in outcomes]
                symbol = '.'.join(scope) or '<module>'
                point = f'{kind}@{node.col_offset}'
                end = [node.end_lineno, node.end_col_offset]
                rows.append(dict(ref=ref, symbol=symbol, point=point, end=end,
                                 ast_path=location, condition='',
                                 outcomes=outcomes, seen=[], links={}, category='unknown',
                                 applies='', basis='', effect='', next=''))
            for field, value in ast.iter_fields(node):
                if isinstance(value, ast.AST):
                    visit(value, scope, f'{location}.{field}')
                elif isinstance(value, list):
                    for i, child in enumerate(value):
                        if isinstance(child, ast.AST):
                            visit(child, scope, f'{location}.{field}[{i}]')
        visit(tree, [], 'Module')
    distinguish(rows)
    return rows


def distinguish(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row['ref'], row['symbol'], row['point']].append(row)
    # Preserve unambiguous legacy keys. Never assign a shared legacy key
    # to one arbitrary expression, even when both spans coincide.
    for group in groups.values():
        if len(group) > 1:
            counts = Counter(tuple(r['end']) for r in group)
            for row in group:
                end = tuple(row['end'])
                row['point'] += f'-{end[0]}:{end[1]}'
                if counts[end] > 1:
                    row['point'] += '#' + row['ast_path']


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
    parser.add_argument('--dependencies', action='store_true',
                        help='Follow candidate Python imports inside the source root')
    args = parser.parse_args()
    if args.dependencies:
        import runpy
        discover = runpy.run_path(str(Path(__file__).with_name('dependencies.py')))['discover']
        draft = discover(args.root, args.files)
        draft['inventory'] = scan(args.root, draft['files'])
        plan = runpy.run_path(str(Path(__file__).with_name('preflight.py')))['handler_plan']
        draft['audit_plan'] = plan(draft['inventory'])
        print(json.dumps(draft, ensure_ascii=False, indent=2))
        raise SystemExit
    print(json.dumps(scan(args.root.resolve(), args.files), ensure_ascii=False, indent=2))
