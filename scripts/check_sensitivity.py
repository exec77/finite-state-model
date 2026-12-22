"""Offline, isolated perturbations of the bundled example. No project imports."""
from pathlib import Path
import json
import runpy
from copy import deepcopy

root = Path(__file__).resolve().parents[1]
analyze = runpy.run_path(str(root / 'scripts/build.py'))['analyze']
assets = root / 'assets'
base = json.loads((assets / 'example.json').read_text())[0]


def run(model):
    return analyze(model, assets.resolve())[0]


def branch(m, name, src, dst):
    m['states'][src]['events'][name] = ['yes']
    m['edges'][name] = dict(m['edges']['open'], src=src, dst=dst, event=name,
                            cases=['yes'], label=name, action=name, effect=dst,
                            guard=name, proof='Учебная мутация')


# Execute only the bundled, owned positive control. Never load a target project.
album = {}
assert list(runpy.run_path(str(assets / 'example.py'))['run'](1, album)) == base['demo']
assert album['photo'] == (bytes([128]), bytes([64]))
assert 'start' in run(base)['must']
print('OK · передача, повторная проверка и выдача')

m = deepcopy(base)
del m['edges']['good']
assert any('пропуск' in x for x in run(m)['issues'])
print('OK · нет назначения для допустимого входа')

for name, src, dst in [('reread', 'check', 'check'), ('other_task', 'start', 'start'),
                       ('regression', 'again', 'fix')]:
    m = deepcopy(base)
    branch(m, name, src, dst)
    d = run(m)
    assert 'start' in d['can'] and 'start' not in d['must'] and name in d['loops']
    print('OK ·', d['loops'][name])

m = deepcopy(base)
m['edges']['join']['handoff'] = False
assert any('join' in x for x in run(m)['issues'])
print('OK · получатель не принял передачу')

m = deepcopy(base)
m['states']['end']['owed'] = ['album']
assert not run(m)['can'] and run(m)['unsafe']
print('OK · ложный успех с долгом')

m = deepcopy(base)
m['required_parts'] = ['original', 'preview']
parts = dict(original='new', preview='new')
m['states']['end'].update(version='new', delivery_versions=parts)
assert 'start' in run(m)['must']
parts['preview'] = 'old'
assert not run(m)['can'] and run(m)['unsafe']
del parts['preview']
assert not run(m)['can']
print('OK · смешанный и неполный комплект')

m = deepcopy(base)
branch(m, 'remark', 'again', 'fix')
m['exclude_future'] = {'remark': dict(reason='Контрольное исключение', risk='Потеря законного замечания')}
d = run(m)
assert 'start' in d['suffix']['must'] and 'start' not in d['must']
assert 'start' in d['suffix']['restore']['remark']['lost']
print('OK · возврат законного замечания снимает гарантию')

m = deepcopy(base)
m['states']['lost'] = dict(m['states']['save'], actions=['Ждать утраченную квитанцию'],
                           events={}, wake='')
branch(m, 'loss', 'save', 'lost')
m['exclude_future'] = {'loss': dict(reason='Новых потерь нет', risk='Старая потеря сохраняется')}
d = run(m)
assert 'start' in d['suffix']['must'] and d['suffix']['blocked'] == ['lost']
assert 'lost' not in d['suffix']['can']
print('OK · сохранён тупик после прежней потери')
