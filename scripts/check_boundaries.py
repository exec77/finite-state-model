"""Offline cross-checks using only the bundled, owned teaching fixture."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import runpy

here = Path(__file__).resolve().parent
assets = here.parent/'assets'
analyze = runpy.run_path(str(here/'build.py'))['analyze']
fixture = runpy.run_path(str(assets/'locker.py'))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--examples', type=Path)
output = parser.parse_args().examples
if output:
    output.mkdir(parents=True, exist_ok=False)

def save(name, m):
    if output:
        copy = deepcopy(m)
        kind = name.split('-')[0]
        if kind == 'review':
            copy['demo'] = ['size','rotate'] + (['againSize'] if name.endswith('before') else ['shrink','deliver'])
        if kind == 'recovery':
            copy['demo'] = ['exception'] + ([] if name.endswith('before') else ['next_exception','deliver'])
        copy.update(title={'review':'Проверка размеров','merge':'Слияние замечаний','recovery':'Повторный отбор'}[kind],
                    version='Учебная модель. Код проверок в locker.py, граф дополнен вручную',
                    scope='Проверка разметки на копии базового примера',
                    observations='Обезличенные входы, без реальных операций',
                    delta='Проверяется соответствие добавленных переходов и размеченных условий.')
        (output/(name+'.json')).write_text(json.dumps([copy],ensure_ascii=False,indent=2))

refs = ['locker.py:2:13']
stages = ['Приём','Выдача']
rule = 'Результат выдан после проверки'


def state(label, owed, wake='Обработчик', count=0):
    return dict(actions=[label], stage=(stages+[''])[count], done=stages[:count],
                owner='Пункт выдачи', wake=wake, owed=owed, checks={rule: True}, events={},
                tip=[label, 'Одна заявка', rule, ', '.join(owed) or 'Выдача', wake or 'Нет обработчика'])


def run(m):
    return analyze(m, assets)[0]


def branch(m, key, src, dst, **extra):
    m['states'][src]['events'][key] = ['yes']
    m['edges'][key] = dict(src=src, dst=dst, event=key, priority=0, safe=True, handoff=True,
                           actor='Пункт выдачи', recovery='По правилам модели', settled=[],
                           cases=['yes'], label=key, action=key, effect=dst,
                           guard=key, proof='Учебная мутация', refs=refs)
    m['edges'][key].update(extra)


base = dict(title='Посылка', version='Учебная', stages=stages, starts=['start'], edges={},
            demo=['open','deliver'], invariants=[rule], scope='Пункт выдачи', human='Подать заявку',
            goal='Получатель забрал посылку', basis='Одна заявка и конечные классы записей',
            coverage='Только учебные ветви', limits='Общие вход и выдача заданы как допущения.',
            observations='Изолированная модель', target='Выдача', delta='Изменение правила',
            progress='Проверить все допустимые продолжения',
            states=dict(start=state('Принять заявку',['parcel']),check=state('Подготовить выдачу',['parcel'], count=1),
                        end=dict(state('Посылка получена',[],count=2),terminal='goal',receipt='Получено')))
branch(base, 'open','start','check')
branch(base, 'deliver','check','end',settled=['parcel'])


def recovery(repair):
    m = deepcopy(base)
    windows = {}
    m['boundaries'] = dict(transfers=[dict(id='parcel', windows=windows)], exceptions=[])
    for window, phase in [('before_send','held'), ('after_send','pending'),
                          ('after_effect','pending'), ('after_receipt','received'), ('exception','error')]:
        record = dict(phase=phase, approved=True)
        s = 'restart_'+window
        label = dict(before_send='До отправки', after_send='После отправки', after_effect='После исполнения',
                     after_receipt='После квитанции', exception='Ошибка проверки')[window]
        m['states'][s] = state(label, ['parcel'], 'Повторный отбор')
        branch(m, window, 'start', s)
        filters = []
        row = dict(id=window, refs=refs, start='start', path=[window], record=record,
                   scope='All choices in recover', filters=filters)
        if window == 'exception':
            m['boundaries']['exceptions'].append(row)
        else:
            windows[window] = row
        rules = [('queued','assign'),('received','apply'),('pending','reconcile' if repair else 'send')]
        if repair:
            rules += [('held','send'),('error','assign')]
        for name, action in rules:
            condition = dict(phase=[name])
            if name == 'error':
                condition['approved'] = [True]
            filters.append(dict(id=name, when=condition, refs=refs, action=action,
                                recipient='locker', path=['next_'+window]))
        actual = fixture['recover'](record, repair)
        if actual:
            branch(m, 'next_'+window, s, 'check', operation=actual)
    return m


save('recovery-before', recovery(False))
save('recovery-after', recovery(True))
broken, fixed = run(recovery(False)), run(recovery(True))
assert len(broken['boundaries']['findings']) == 4
assert set(broken['no_path']) == {'restart_before_send','restart_exception'}
assert all(not fixed['boundaries'][k] for k in ('unknown','findings'))
assert fixed['must'] == fixed['reachable']
m = recovery(True)
del m['boundaries']['transfers'][0]['windows']['after_send']
del m['boundaries']['exceptions'][0]['record']['approved']
assert len(run(m)['boundaries']['unknown']) == 2
m = recovery(True)
m['edges']['next_exception']['operation'] = 'reread'
assert run(m)['boundaries']['unknown']
print('OK четыре окна обрыва, фильтры исключения, пропуск, чтение вместо назначения')

for repair in (False, True):
    m = deepcopy(base)
    groups = [{'old'}, {'old','parcel'}, {'parcel'}]
    delivered = fixture['recipient'](*groups, {'old'}, repair)
    m['states']['start']['owed'] = ['old','parcel']
    m['edges']['open'].update(refs=['locker.py:20:22'], settled=['old'], decision=dict(withdrawn=['old'], assigned=sorted(delivered)))
    sources = [dict(id=str(j), required=sorted(items), refs=['locker.py:20:22']) for j, items in enumerate(groups)]
    m['boundaries'] = dict(merges=[dict(id='review', start='start', path=['open'], sources=sources, scope='Все обязательные пункты одного комплекта',
                                        refs=['locker.py:20:22'])])
    m['states']['check']['actions'] = ['Получены пункты ' + ', '.join(sorted(delivered))]
    save('merge-after' if repair else 'merge-before', m)
    assert bool(run(m)['boundaries']['findings']) != repair
print('OK три источника, отзыв и фактическое назначение')

for repair in (False, True):
    m = deepcopy(base)
    a, b = (11,9), (9,11)
    for s, dims in [('wide',a), ('tall',b)]:
        m['states'][s] = state('Размер %d × %d' % dims, ['parcel']+sorted(fixture['inspect_parcel'](*dims)))
    branch(m, 'size', 'start', 'wide')
    branch(m, 'rotate', 'wide', 'tall', settled=['length'])
    branch(m, 'shrink', 'tall', 'check', settled=['width'])
    if not repair:
        branch(m, 'againSize', 'tall', 'wide', settled=['width'])
    for key in ('size','rotate','shrink','againSize'):
        if key in m['edges']:
            m['edges'][key]['refs'] = ['locker.py:16:17']
    keys = ['rotate','shrink' if repair else 'againSize']
    answers = {}
    for k, dims in zip(keys, [b, (9,9) if repair else a]):
        actual = fixture['inspect_parcel'](*dims)
        assert actual == set(m['states'][m['edges'][k]['dst']]['owed'])-{'parcel'}
        answers[k] = dict(example=list(dims), basis='Каждое измерение не более 10', valid=True)
    m['boundaries'] = dict(reviews=[dict(id='sizes', start='wide', path=keys, answers=answers,
                                         measure=dict(wide=2,tall=1,check=0), refs=['locker.py:16:17'])])
    save('review-after' if repair else 'review-before', m)
    d = run(m)
    assert 'wide' in d['can'] and ('wide' in d['must']) == repair
    assert bool(d['boundaries']['findings']) != repair
    assert d['boundaries']['checks'][0]['reopened'] == ([] if repair else ['length'])
    if not repair:
        review=m['boundaries']['reviews'][0]
        review.update(versions=['one','two','three'],repeat_basis='Размеры вновь совпали, правило измерения неизменно')
        answers['rotate']['version']='two'
        answers['againSize']['version']='three'
        assert run(m)['boundaries']['findings']
        answers['againSize']['version']='two'
        assert not run(m)['boundaries']['findings']
        answers['againSize']['version']='three'
        unannotated = deepcopy(m)
        del unannotated['boundaries']
        assert any('length' in r['reopened'] for r in run(unannotated)['regressions'])
        answers.clear()
        assert run(m)['boundaries']['unknown'] and not run(m)['boundaries']['findings']
print('OK допустимый повтор с выходом, отсутствие примера, убывающий вариант')

# Separate negative controls for stale refusals, exhausted retries and semantic validity.
for reason in ('finalRefusal','parseFailure'):
    m = deepcopy(base)
    branch(m, reason, 'start', 'start')
    assert 'start' not in run(m)['must']
    m['edges'][reason]['dst'] = 'check'
    assert 'start' in run(m)['must']
m = deepcopy(base)
m['invariants'].append('Описание соответствует содержимому')
for node in m['states'].values():
    node['checks'][m['invariants'][-1]] = True
m['states']['end']['checks'][m['invariants'][-1]] = False
assert run(m)['unsafe'] and 'start' in run(m)['must']
m['states']['end']['checks'][m['invariants'][-1]] = True
assert not run(m)['unsafe']
print('OK размеченные повторы отказа и разбора, пригодность отдельно от формата')

with TemporaryDirectory() as temp:
    root = Path(temp)
    (root/'pkg').mkdir()
    (root/'pkg/__init__.py').write_text('')
    (root/'pkg/entry.py').write_text('from .rules import select\ntry:\n    select()\nexcept Exception:\n    state = save()\n')
    (root/'pkg/rules.py').write_text('import pkg.entry\nfrom missing import thing\nraise RuntimeError()\n')
    draft = runpy.run_path(str(here/'dependencies.py'))['discover'](root,['pkg/entry.py'])
    assert len(draft['files']) == 3 and any(not x['candidates'] for x in draft['imports'])
    assert any(x['call']=='save' and x['handler']==4 for x in draft['candidates'])
print('OK локальные зависимости, цикл импорта, запись из обработчика без исполнения')

for fixed in (False,True):
    m = recovery(True)
    m['required_cases']=[]
    m['audit_plan']=[]
    del m['boundaries']['exceptions']
    original=m['boundaries']['transfers'].pop()
    for resource in ('shelf','label'):
        op=deepcopy(original)
        op.update(id=resource,variant='first')
        sample={}
        for point,case in op['windows'].items():
            first = resource+point
            src = 'restart_'+point
            dst = 'held'+first
            m['states'][dst] = deepcopy(m['states'][src])
            m['states'][dst]['events']={}
            branch(m,first,'start',dst,resource=resource)
            actual=fixture['recover'](case['record'],fixed or resource=='shelf' or point!='before_send')
            if actual:
                branch(m,'resume'+first,dst,'check',operation=actual)
            for choice in case['filters']:
                choice['path']=['resume'+first]
            case['path']=[first]
            sample[point]=dict(path=[first],steps={first:dict(resource=resource)},record={'approved':True})
            if not fixed and resource=='label' and point=='before_send':
                case['filters']=[r for r in case['filters'] if r['id']!='held']
        m['boundaries']['transfers'].append(op)
        m['required_cases'].append(dict(kind='transfers',id=resource,variants=['first'],refs=refs,
            samples={'first':sample}))
        m['audit_plan'].append(dict(kind='transfers',id=resource,variant='first',refs=refs,
            filters={p:[r['id'] for r in c['filters']] for p,c in op['windows'].items()}))
        m['audit_plan'].append(dict(kind='retries',id=resource,variant='first',refs=refs,
                                    open='Повтор проверяется отдельным примером'))
    d=run(m)
    assert all(v['status']=='matched' for v in d['preflight']['variants'])
    assert d['preflight']['summary'].get('blocked',0)==int(not fixed)
    assert ('heldlabelbefore_send' in d['no_path'])!=fixed
    op['windows']['before_send']['path']=['shelfbefore_send']
    assert run(m)['preflight']['variants'][1]['status']=='incomplete'
print('OK независимые ресурсы, остановка до отправки и подмена соседним запросом')
