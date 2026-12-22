"""Static local import closure and review candidates. Never import project code."""
import ast
from collections import deque, defaultdict
import runpy
from pathlib import Path


def discover(root, files):
    root = root.resolve()
    signals = runpy.run_path(str(Path(__file__).with_name('signals.py')))
    writes, reads = {}, defaultdict(set)
    todo = deque(files)
    visited, imports, candidates = set(), [], []

    def resolve(parts):
        if not parts or any(not p.isidentifier() for p in parts):
            return []
        base = root.joinpath(*parts)
        found = []
        for candidate in (base.with_suffix('.py'), base/'__init__.py'):
            path = candidate.resolve()
            if root in path.parents and path.is_file() and path.suffix == '.py':
                found.append(str(path.relative_to(root)))
        return found

    while todo:
        path = (root/todo.popleft()).resolve()
        if root not in path.parents or path.suffix != '.py' or not path.is_file():
            raise ValueError(path)
        name = str(path.relative_to(root))
        if name in visited:
            continue
        visited.add(name)
        tree = ast.parse(path.read_bytes(), filename=name)
        signals['collect'](tree, name, writes, reads)
        package = list(Path(name).parent.parts)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                prefix = []
                if isinstance(node, ast.ImportFrom):
                    if node.level:
                        prefix = package[:len(package)-node.level+1] if node.level <= len(package) else ['?']
                    if node.module:
                        prefix += node.module.split('.')
                for alias in node.names:
                    parts = prefix + alias.name.split('.')
                    matches = set(resolve(prefix if isinstance(node, ast.ImportFrom) else []))
                    matches.update(resolve(parts))
                    resolved = sorted(matches)
                    # Initializers may register consumers as a side effect.
                    for j in range(1, len(parts)):
                        matches.update(p for p in resolve(parts[:j]) if p.endswith('/__init__.py'))
                    imports.append(dict(ref=f'{name}:{node.lineno}:{node.lineno}',
                                        symbol='.'.join(parts), candidates=resolved, initializers=sorted(matches-set(resolved))))
                    todo.extend(sorted(matches))
        def walk(node, scope, handler, location):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                scope = scope + [node.name]
                handler = None
            if isinstance(node, ast.ExceptHandler):
                handler = node.lineno
            if isinstance(node, (ast.Call, ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr,
                                 ast.ExceptHandler, ast.Raise, ast.Return, ast.If)):
                target = node.func if isinstance(node, ast.Call) else None
                if isinstance(target, (ast.Name, ast.Attribute)):
                    target = target.id if isinstance(target, ast.Name) else target.attr
                else:
                    target = None
                candidates.append(dict(ref=f'{name}:{node.lineno}:{node.end_lineno}',
                                       symbol='.'.join(scope) or '<module>', kind=type(node).__name__,
                                       call=target, handler=handler, ast_path=location))
            for field, value in ast.iter_fields(node):
                for j, child in enumerate(value if isinstance(value, list) else [value]):
                    if isinstance(child, ast.AST):
                        walk(child, scope, handler, f'{location}.{field}[{j}]')
        walk(tree, [], None, 'Module')
    return dict(files=sorted(visited), imports=imports, candidates=candidates,
                signals=signals['index'](writes, reads))
