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

# Independent scanner exercise: only parse this temporary text.
from tempfile import TemporaryDirectory
from collections import deque
with TemporaryDirectory() as temp:
    folder = Path(temp)
    sample = folder/'observatory.py'
    sample.write_text("""class Camera:
    def expose(self, dark, clear, idle):
        super().__init__()
        if dark and clear or idle:
            buffer().read().strip()
        for star in catalogue:
            record(star)
""", encoding='utf8')
    rows = scan(folder, [sample.name])
    assert rows == scan(folder, [sample.name])
    review = runpy.run_path(str(root/'scripts/inventory.py'))['review']
    assert review(rows, set(), lambda ref: None)['points'] == len(rows)
    for line, kind, expected in [(3,'Call',2), (4,'BoolOp',2), (5,'Call',3)]:
        points = [r for r in rows if r['ref'].endswith(f':{line}:{line}') and r['point'].startswith(kind)]
        assert len(points) == len({r['point'] for r in points}) == expected
    guard = next(r for r in rows if r['point']=='If@8')
    loop = next(r for r in rows if r['point']=='For@8')
    assert not loop['ast_path'].startswith(guard['ast_path']+'.')
    assert any(r['ast_path'].startswith(guard['ast_path']+'.body[') for r in rows)
    # An unambiguous old binding keeps its original three-part key.
    guard.pop('ast_path')
    guard.pop('end')
    guard['links'] = {'body':['expose']}
    assert not review(rows, {'expose'}, lambda ref: None)['unlinked']
print('OK · вложенные вызовы и условия, границы тела, прежняя привязка')

tools = runpy.run_path(str(root/'scripts/build.py'))
class MeasuredQueue(deque):
    pops = 0

    def popleft(self):
        MeasuredQueue.pops += 1
        return super().popleft()

ranker = tools['ranks']
ranker.__globals__['deque'] = MeasuredQueue
graph = {'end':[]}
last = ['end']
for depth in range(1, 21):
    layer = [f'{depth}_{j}' for j in range(2)]
    for s in layer:
        graph[s] = [(v, k) for v in last for k in ('first','second')]
    last = layer
graph[last[0]].append((last[0], 'hold'))
for cuts in (set(), {'hold'}, {'hold','second'}, {'first','second','hold'}):
    domain = set(graph)
    _, must, _ = tools['outcomes'](domain, graph, {'end'}, set(), cuts)
    MeasuredQueue.pops = 0
    values = ranker(graph, {'end'}, must, cuts)
    assert MeasuredQueue.pops == len(must)
    if 'first' in cuts:
        assert values == {'end':0}
    else:
        assert (last[0] in values) == ('hold' in cuts)
        assert all(rank == int(s.split('_')[0]) for s, rank in values.items() if s != 'end')
print('OK · однократное назначение ранга, параллельные дуги, исключения и петля')

# A final map can arrive before a draft starts. A pending draft must
# then be skipped. The paired models differ in effects, not topology.
clean = deepcopy(base)
branch(clean, 'late', 'check', 'check')
clean['exclude_future'] = {'late':dict(reason='Нет новых задержек', risk='Ранний результат уже сохранён')}
fault = deepcopy(clean)
fault['edges']['good'].update(safe=False, handoff=False, action='Запуск черновика после итоговой карты')
fault['edges']['late']['safe'] = False
a, b = run(clean), run(fault)
forward, reverse = compare(a,b), compare(b,a)
assert not any(compare(a,a).values()) and not any(compare(b,b).values())
for kind in ('issues', 'unsafe'):
    for prefix in ('', 'conditional_'):
        entries = forward[prefix+'added_'+kind]
        assert entries == reverse[prefix+'resolved_'+kind]
        assert any('good' in msg for msg in entries)
assert len(forward['added_unsafe']) == 2 and len(forward['conditional_added_unsafe']) == 1
print('OK · изменение эффекта без изменения структуры, в том числе после исключений')

# Acquisition finished; cancellation of a running auxiliary calculation
# does not establish that the worker stopped.
m = deepcopy(base)
m['states']['stop_worker'] = dict(m['states']['end'], terminal=None, delivered=True,
    background=['stop'], actions=['Подтвердить остановку'], events={}, owner='Станция', wake='Сверка')
m['edges']['give']['dst'] = 'stop_worker'
branch(m, 'ack', 'stop_worker', 'end')
m['edges']['ack']['background_settled'] = ['stop']
m['demo'].append('ack')
branch(m, 'delay', 'check', 'check')
m['exclude_future'] = {'delay':dict(reason='Связь восстановлена', risk='Возможен поздний ответ')}
a = run(m)
branch(m, 'stale', 'stop_worker', 'stop_worker')
b = run(m)
assert a['must'] == b['must'] and a['suffix']['must'] == b['suffix']['must']
for prefix in ('', 'conditional_'):
    lost = compare(a,b)[prefix+'lost_drained']
    assert 'stop_worker' in lost and lost == compare(b,a)[prefix+'gained_drained']
assert 'start' in compare(a,b)['conditional_lost_drained']
print('OK · сохранённая выдача при потере завершения фона и обратное изменение')
