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

compare = runpy.run_path(str(root/'scripts/compare.py'))['compare']
delta = compare(run(base), d)
assert delta['new_without_path'] == ['lost'] and delta['added_edges'] == ['loss']
assert d['suffix']['rank']['start'] == 6 and 'lost' not in d['suffix']['rank']
print('OK · добавление состояния потери и ранг после исключения')

# A was confirmed earlier. The very next decision reopens it.
for extra in ([], ['C']):
    m = deepcopy(base)
    m['states']['start']['owed'] = ['A','B'] + extra
    m['states']['check']['owed'] = ['B'] + extra
    m['edges']['open'].update(settled=['A'], decision=dict(confirmed=['A']))
    for k in ('good','bad'):
        m['edges'][k].update(settled=['B'], decision=dict(confirmed=['B'], opened=['A'], assigned=['A']))
    for s in ('fix','again','pair','save'):
        m['states'][s]['owed'] = ['A'] + extra
    m['edges']['give']['settled'] = ['A'] + extra
    ok = run(m)
    assert not ok['issues'] and not ok['unsafe']
    m['states']['pair']['owed'] = extra
    m['edges']['good']['decision']['assigned'] = extra
    bad = run(m)
    assert any('неверный остаток' in x for x in bad['unsafe'])
    assert any('пустое' in x for x in bad['issues']) == (not extra)
print('OK · повторное открытие с остатком и без него')

m = deepcopy(base)
m['states']['start']['owed'] = ['B','album']
m['edges']['open'].update(settled=['B'], decision=dict(withdrawn=['B'], repair=['album']))
assert not run(m)['unsafe']
m['edges']['open']['decision']['repair'] = ['B']
assert any('несовместимые' in x for x in run(m)['unsafe'])
print('OK · снятие и обязательная правка одного пункта, независимая правка допустима')

m = deepcopy(base)
m['states']['cleanup'] = dict(m['states']['end'], terminal=None, delivered=True, background=['verify'],
                              actions=['Сверить отправку'], events={}, owner='Сервис', wake='Проверка')
m['edges']['give']['dst'] = 'cleanup'
branch(m, 'finish', 'cleanup', 'end')
m['edges']['finish']['background_settled'] = ['verify']
m['demo'].append('finish')
assert 'start' in run(m)['drained']
branch(m, 'wait', 'cleanup', 'cleanup')
d = run(m)
assert 'start' in d['must'] and 'start' not in d['drained'] and 'wait' in d['loops']
del m['edges']['finish']['background_settled']
assert any('фоновой' in x for x in run(m)['issues'])
for access in ['redirect','simulated','unknown']:
    m = deepcopy(base)
    m['states']['end']['access'] = access
    assert not run(m)['can'] and run(m)['unknown']
print('OK · фоновая сверка независима от выдачи, подмена доступа не засчитывается')

scan = runpy.run_path(str(root/'scripts/inventory.py'))['scan']
rows = scan(assets, ['example.py'])
m = deepcopy(base)
row = next(r for r in rows if r['point'].startswith('If@'))
row.update(condition='Исправление', applies='да', basis='Трасса отсутствует',
           effect='Изменение данных', next='Проверить вход', links={'body':['retry']})
m['inventory'] = [row]
audit = run(m)['inventory']
assert audit['categories'] == {'unknown':1} and len(audit['gaps'][0]['missing']) == 2
assert audit['unmapped'] and 'give' in audit['unlinked']
row.update(seen=['body'], category='mismatch')
assert run(m)['inventory']['mismatch']
m['inventory'].append(row)
try:
    run(m)
except ValueError as exc:
    assert 'Повтор точки' in str(exc)
else:
    raise AssertionError('duplicate branch')
print('OK · две ненаблюдавшиеся стороны одной ветви, разрыв обратной связи, повтор записи')

# Model the failure suffix after a finite number of bad answers. A good
# replacement is available, but a local step may never request it.
for key in ('repair_parts_only', 'read_rejected_plan', 'missing_index'):
    m = deepcopy(base)
    work = m['states']['fix']
    work['components'] = {'open':key, 'source':'ready'}
    m['demo'] = ['open','bad']
    del m['edges']['retry']
    work['events'] = {}
    if key != 'missing_index':
        branch(m, key, 'fix', 'fix')
        m['demo'].append(key)
    else:
        work['wake'] = ''
    d = run(m)
    assert 'fix' not in d['can'] and 'start' not in d['must']
    assert key in d['loops'] or (key == 'missing_index' and not work['events'])
    branch(m, 'request_new', 'fix', 'again')
    if key != 'missing_index':
        del m['edges'][key], work['events'][key]
    work['wake'] = 'Восстановление сохранённой работы'
    m['demo'] = ['open','bad','request_new','pass2','join','give']
    assert 'start' in run(m)['must']
    print('OK ·', key, '→ восстановлено продолжение')
