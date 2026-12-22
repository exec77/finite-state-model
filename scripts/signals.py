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
            handler = writes[key] = dict(symbol=scope, fields=defaultdict(set), exits=[], calls=[])
        if handler is not None:
            if isinstance(node, (ast.Return, ast.Raise, ast.Break, ast.Continue, ast.Pass)):
                handler['exits'].append([ref(node), type(node).__name__])
            if isinstance(node, ast.Call):
                handler['calls'].append(ref(node))
            if isinstance(node, ast.Dict):
                for key in node.keys:
                    if field(key):
                        handler['fields'][field(key)].add(ref(node))
            if isinstance(node, ast.keyword) and node.arg:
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
             for other,ref,symbol in sorted(reads[key])] for key in sorted(keys)})
