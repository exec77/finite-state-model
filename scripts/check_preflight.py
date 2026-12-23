"""Known controls, using only the bundled library functions and annotated graphs."""
import argparse
import json
import runpy
from pathlib import Path

here = Path(__file__).resolve().parent
assets = here.parent/'assets'
analyze = runpy.run_path(str(here/'build.py'))['analyze']
scan = runpy.run_path(str(here/'inventory.py'))['scan']
plan = runpy.run_path(str(here/'preflight.py'))
fixture = runpy.run_path(str(assets/'library.py'))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--examples', type=Path)
output = parser.parse_args().examples
if output:
    output.mkdir(parents=True, exist_ok=False)

rule = 'Выдача только после принятия'
stages = ['Бронь','Выдача']


def state(label, owed, done=0):
    return dict(actions=[label], owner='Библиотека', wake='Обход', events={}, owed=owed,
                stage=(stages+[''])[done], done=stages[:done], checks={rule:True},
                tip=[label,'Заявка',rule,label,'Обход'])


def edge(m, key, src, dst, **extra):
    m['states'][src]['events'][key] = ['yes']
    e = dict(src=src,dst=dst,event=key,cases=['yes'],label=key,actor='Библиотека',priority=0,
             action=key,guard=key,effect=dst,proof='Учебная ветвь',recovery='По модели',
             refs=['library.py:1:1'],safe=True,handoff=True,settled=[])
    e.update(extra)
    m['edges'][key] = e


def model(title):
    m = dict(title=title,version='Учебные функции и вручную заданные переходы',scope='Одна бронь',
             starts=['start'],states=dict(start=state('Принять бронь',['book']),
             ready=state('Подготовить книгу',['book'],1),
             end=dict(state('Книга получена',[],2),terminal='goal',receipt='Книга у читателя')),
             stages=stages,invariants=[rule],edges={},demo=['prepare','give'],human='Заявка',
             goal='Читатель получил книгу',basis='Конечные классы заявок',coverage='Учебные входы',
             limits='Вход и выдача заданы по условию',observations='Изолированный пример',
             target='Выдача',delta='Проверить разметку',progress='Сверить продолжения',
             audit_plan=[],boundaries={})
    edge(m,'prepare','start','ready')
    edge(m,'give','ready','end',settled=['book'])
    return m


def test(m, name=None):
    if output and name:
        (output/(name+'.json')).write_text(json.dumps([m],ensure_ascii=False,indent=2))
    return analyze(m, assets)[0]


def clean(d):
    assert not d['preflight']['gaps'] and not d['boundaries']['unknown'] and not d['boundaries']['findings']


def add(m, kind, row, **requirements):
    m['audit_plan'].append(dict(kind=kind,id=row['id'],variant=row.get('variant',''),refs=row['refs'],**requirements))
    m['boundaries'].setdefault(kind,[]).append(row)


m = model('История проверок')
for complete, advance, variant in [(True,True,'full'),(False,True,'partial'),(True,False,'early')]:
    steps = [dict(op='write',key=10,complete=True), dict(op='write',key=11,complete=complete),
             dict(op='write',complete=True)]
    if advance:
        steps.append(dict(op='advance',by=1))
    steps.append(dict(op='read',lower=10,index=-2,expected=11 if complete and advance else 10))
    add(m,'history',dict(id='log',variant=variant,initial=12,steps=steps,refs=['library.py:4:11']))
    d = test(m)
    clean(d)
    selected = d['boundaries']['checks'][-1]['reads'][0]['selected']
    assert selected == fixture['select_previous'](complete,advance)
test(m,'history')
m['boundaries']['history'][0]['steps'][-1]['expected'] = 10
assert len(test(m)['boundaries']['findings']) == 1
m['boundaries']['history'][0]['steps'][-1]['index'] = -5
assert test(m)['boundaries']['unknown'] and not test(m)['boundaries']['findings']
print('OK история · полная, неполная, чтение до инкремента, неверное предположение, нет записи')

rows = scan(assets,['library.py'])
handlers = plan['handler_plan'](rows)
assert len(handlers)==2
for repair in (False,True):
    m = model('Запущенная бронь')
    m['inventory'] = [r for r in rows if r['point'].startswith('ExceptHandler@')]
    record, action = fixture['renew'](True,repair)
    rules = [dict(id='first',when={'started':[False]}),dict(id='continue',when={'started':[True],
             'phase':['waiting' if repair else 'ready']})]
    for r in rules:
        r.update(refs=['library.py:20:28'],recipient='Оператор',action='assign',path=['resume'])
    m['states']['failed'] = state('Сбой проверки',['book'])
    edge(m,'error','start','failed',refs=['library.py:20:24'])
    if repair:
        edge(m,'resume','failed','ready',operation='assign')
    m['demo']=['error']+(['resume','give'] if repair else [])
    add(m,'exceptions',dict(id=handlers[0]['id'],start='start',path=['error'],refs=['library.py:20:28'],
        scope='Два фильтра',record=record,filters=rules),filters=['first','continue'],record={'started':True})
    assert plan['check_plan'](m)['gaps']
    m['audit_plan'].append(dict(handlers[1],exclude=True,basis='В этой функции ключ всегда задан'))
    d = test(m,'error-'+('after' if repair else 'before'))
    assert ('failed' in d['no_path']) != repair
    assert not d['preflight']['gaps'] and bool(d['boundaries']['findings']) == (action is None)
    if repair:
        clean(d)
        rules.pop()
        assert test(m)['preflight']['gaps'] and not test(m)['boundaries']['findings']
        assert plan['check_plan'](model('Пустой'), rows)['handlers']==2
print('OK два обработчика, пропущенный фильтр и уже начатая работа')

for late in (True,False):
    m = model('Отзыв из предыдущей группы')
    m['states']['start']['owed'].append('extra')
    assigned = fixture['review']({'extra','book'},{'extra'},late)
    m['edges']['prepare'].update(decision=dict(withdrawn=['extra'],assigned=sorted(assigned)),settled=['extra'])
    sources = [dict(id=k,required=v,refs=['library.py:14:17']) for k,v in
               [('early',[]),('prior',['extra']),('current',['book'])]]
    order = ['early','current']+(['decide','prior'] if late else ['prior','decide'])+['deliver']
    add(m,'merges',dict(id='bundle',refs=['library.py:14:17'],sources=sources,order=order,
        start='start',path=['prepare'],scope='Все группы'),sources=['early','prior','current'],absent=['early'])
    d = test(m,'merge-'+('before' if late else 'after'))
    assert bool(d['boundaries']['findings']) == late and not d['boundaries']['unknown']
    if not late:
        clean(d)
        sources[0]['required']=['extra']
        assert test(m)['preflight']['gaps']
print('OK слияние без раннего сообщения и два порядка отзыва')

for fixed in (False,True):
    m = model('Содержание комплекта')
    m['required_parts'] = ['ticket','guide']
    m['states']['end'].update(version='v',delivery_versions={'ticket':'v','guide':'v'})
    for part in m['required_parts']:
        add(m,'artifacts',dict(id=part,version='v',start='start',path=['prepare','give'],
            expected='collect',observed=fixture['instruction'](fixed or part=='ticket'),
            recipient='Читатель',refs=['library.py:31:32'],basis='Проверка действия',
            recovery='used' if fixed else 'bypassed'))
    d = test(m,'parts-'+('after' if fixed else 'before'))
    assert d['must']==d['reachable'] and bool(d['boundaries']['findings']) != fixed
    if fixed:
        clean(d)
        m['audit_plan'].pop()
        m['boundaries']['artifacts'].pop()
        assert test(m)['preflight']['gaps']
print('OK верные ID и версии, подмена действия и обход исправления')

for fixed in (False,True):
    m = model('Повтор отказа')
    m['states'].update(first=state('Первый отказ',['book']), blocked=state('Повторный отказ',['book']))
    edge(m,'reject','start','first',failure='same')
    edge(m,'rejectAgain','first','blocked',failure='same')
    action = fixture['resume'](True,True,fixed)
    edge(m,'next','blocked','ready' if fixed else 'blocked',operation=action)
    m['demo']=['reject','rejectAgain','next']+(['give'] if fixed else [])
    edge(m,'adapt','start','first',failure='same')
    for variant in ('initial','changed'):
        add(m,'retries',dict(id='reserve',variant=variant,start='start',path=['reject' if variant=='initial' else 'adapt','rejectAgain'],
            stable='Локальные способы исчерпаны',available=True,permitted=True,next=['next'],
            debt='book',recipient='Оператор',refs=['library.py:35:38']))
    d = test(m,'repeat-'+('after' if fixed else 'before'))
    assert bool(d['boundaries']['findings']) != fixed and ('start' in d['must']) == fixed
    if fixed:
        clean(d)
        m['boundaries']['retries'].pop()
        assert test(m)['preflight']['gaps']
        m['states']['blocked']['owed']=[]
        assert test(m)['boundaries']['findings']
    else:
        m['edges']['rejectAgain']['failure']='different'
        assert test(m)['boundaries']['unknown'] and not test(m)['boundaries']['findings']
        m['edges']['rejectAgain']['failure']='same'
        for row in m['boundaries']['retries']:
            row['permitted']=False
        assert test(m)['boundaries']['unknown'] and not test(m)['boundaries']['findings']
print('OK варианты запуска, одинаковый отказ, разрешение, долг и реальное назначение')

m = model('Две реализации передачи')
for variant in ('initial','changed'):
    m['audit_plan'].append(dict(kind='transfers',id='publish',variant=variant,refs=['library.py:35:38'],
                                filters=['queue']))
    windows = {key:dict(filters=[dict(id='queue')]) for key in
               ('before_send','after_send','after_effect','after_receipt')}
    m['boundaries'].setdefault('transfers',[]).append(dict(id='publish',variant=variant,windows=windows))
assert len(plan['check_plan'](m)['gaps'])==2
for variant in ('initial','changed'):
    add(m,'retries',dict(id='publish',variant=variant,refs=['library.py:35:38']))
assert not plan['check_plan'](m)['gaps']
del windows['after_effect']
assert plan['check_plan'](m)['gaps']
print('OK независимый перечень вариантов и окна передачи')

for fixed in (False,True):
    m=model('Два представления результата')
    m['required_parts']=['screen','print']
    m['states']['end'].update(version='v',delivery_versions={'screen':'v','print':'v'})
    for part in m['required_parts']:
        add(m,'artifacts',dict(id=part,version='v',start='start',path=['prepare','give'],
            expected={'id':'proof','claim':'read'},observed={'id':'proof','claim':'read' if fixed else 'edit'},
            recipient='Читатель',refs=['library.py:31:32'],basis='Источник допускает чтение',
            recovery='used' if fixed else 'bypassed'))
    d=test(m)
    assert len(d['boundaries']['findings'])==(0 if fixed else 2)
print('OK верная ссылка с неподтверждённым утверждением в двух представлениях')

for reason in ('saved','candidate'):
    for fixed in (False,True):
        m=model('Подготовка')
        m['states']['pending']=state('Ожидает подготовки',['book'])
        edge(m,'save','start','pending')
        record=dict(preparation=True,production=False,reason=reason)
        if fixed:
            edge(m,'resume','pending','ready',operation='assign')
        filters=[dict(id='prepare',reader='select',refs=['library.py:20:28'],
                      when=dict(preparation=[True],reason=[reason if fixed else 'ordinary']),
                      action='assign',recipient='Составитель',path=['resume'])]
        add(m,'exceptions',dict(id=reason,record=record,scope='Только подготовка',
            start='start',path=['save'],filters=filters,refs=['library.py:20:28']),
            record=record,filters=['prepare'])
        d=test(m)
        assert ('pending' in d['no_path'])!=fixed and ('pending' in d['must'])==fixed
        assert d['preflight']['summary']==({'traced':1} if fixed else {'blocked':1})
print('OK подхват намерения и исправление ссылки на неприемлемый источник без разрешения на выпуск')
