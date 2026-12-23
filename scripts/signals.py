"""Static hints for handler triage. Never evaluate code or copy field values."""
import ast
from collections import defaultdict


def collect(tree, filename, writes, reads):
    def ref(node):
        return f'{filename}:{node.lineno}:{node.lineno}'

    def field(key):
        if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value.isidentifier():
            return key.value

    def visit(node, scope='', handler=None, condition=False):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = '.'.join(filter(None, (scope, node.name)))
            handler = None
        if isinstance(node, ast.ExceptHandler):
            key = ref(node)+'#ExceptHandler@'+str(node.col_offset)
            handler = writes[key] = dict(symbol=scope, fields=defaultdict(set), exits=[], calls=[], copied=[], cleared=[])
        if handler is not None:
            def hint(name, value):
                if not name or not value:
                    return
                if isinstance(value, ast.Constant) and value.value in (None, ''):
                    handler['cleared'].append(name)
                if ((isinstance(value, ast.Name) and value.id == name)
                    or (isinstance(value, ast.Attribute) and value.attr == name)
                    or (isinstance(value, ast.Subscript) and field(value.slice) == name)
                    or (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                        and value.func.attr == 'get' and value.args and field(value.args[0]) == name)):
                    handler['copied'].append(name)
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(target, ast.Subscript):
                        hint(field(target.slice), node.value)
                    elif isinstance(target, ast.Attribute):
                        hint(target.attr, node.value)
            if isinstance(node, (ast.Return, ast.Raise, ast.Break, ast.Continue, ast.Pass)):
                handler['exits'].append([ref(node), type(node).__name__])
            if isinstance(node, ast.Call):
                handler['calls'].append(ref(node))
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    hint(field(key), value)
                    if field(key):
                        handler['fields'][field(key)].add(ref(node))
            if isinstance(node, ast.keyword) and node.arg:
                hint(node.arg, node.value)
                handler['fields'][node.arg].add(ref(node))
        name = None
        if isinstance(node, ast.Subscript):
            name = field(node.slice)
        elif isinstance(node, ast.Attribute):
            name = node.attr
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == 'get' and node.args):
            name = field(node.args[0])
        if name:
            if isinstance(getattr(node, 'ctx', None), (ast.Store, ast.Del)):
                if handler is not None:
                    handler['fields'][name].add(ref(node))
            else:
                reads[name].add((not condition, ref(node), scope))
        for key, value in ast.iter_fields(node):
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, ast.AST):
                    visit(child, scope, handler, condition or key in ('test','ifs','guard')
                          or isinstance(node, (ast.Compare, ast.BoolOp)))
    visit(tree)


def index(writes, reads):
    for row in writes.values():
        row['fields'] = {name:sorted(locations) for name,locations in row['fields'].items()}
    keys = {k for row in writes.values() for k in row['fields']}
    return dict(handlers=writes, readers={
        key:[dict(ref=ref, symbol=symbol, condition=not other)
             for other,ref,symbol in sorted(reads[key])] for key in sorted(keys | set(reads))})
