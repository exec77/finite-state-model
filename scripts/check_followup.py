"""Offline recovery, omission, and background controls. Only our fixture runs."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import runpy

here = Path(__file__).resolve().parent
assets = here.parent/'assets'
analyze = runpy.run_path(str(here/'build.py'))['analyze']
scan = runpy.run_path(str(here/'inventory.py'))['scan']
discover = runpy.run_path(str(here/'dependencies.py'))['discover']
load = runpy.run_path(str(here/'followup.py'))['load_scans']
fixture = runpy.run_path(str(assets/'dispatch.py'))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--examples', type=Path)
output = parser.parse_args().examples
raw = discover(assets,['dispatch.py'])
raw['inventory'] = scan(assets,['dispatch.py'])
with TemporaryDirectory() as tmp:
    file = Path(tmp)/'scope.json'
    file.write_text(json.dumps(raw))
    source = load([file,file])
    assert len(source['inventory']) == len(raw['inventory'])
    mixed = load([file,'package='+str(file)])
    assert len(mixed['handlers'])==4 and len(mixed['readers']['started'])==2
if output:
    output.mkdir(parents=True,exist_ok=False)
    (output/'scope.json').write_text(json.dumps(raw,ensure_ascii=False,indent=2))


def state(label):
    return dict(actions=[label], owner='Диспетчер', wake='Проверка очереди', events={},
                done=[],stage='Приём',owed=['replace'],checks={'Проверенный результат':True},
                tip=[label,'Заявка','Нужна приёмка','Проверенное решение','Диспетчер'])


def edge(m, name, src, dst, **extra):
    m['states'][src]['events'][name]=['yes']
    e = dict(src=src,dst=dst,event=name,cases=['yes'],label=name,actor='Диспетчер',
             priority=0,safe=True,handoff=True,action=name,guard=name,effect=dst,
             proof='Учебный граф',recovery='По фильтрам',refs=['dispatch.py:4:22'],settled=[])
    e.update(extra)
    m['edges'][name]=e


def model(fixed):
    m = dict(title='Отбор после отказа', version='Учебная модель',scope='Одна заявка',
             starts=['start'],states=dict(start=state('Принять заявку'),task=state('Назначить исправление'),
             end=dict(state('Результат получен'),terminal='goal',receipt='Принято',stage='',done=['Приём'],owed=[])),
             stages=['Приём'], invariants=['Проверенный результат'],edges={},human='Подать заявку',
             goal='Получить проверенный результат',basis='Конечные классы записей',coverage='Два отказа',
             limits='Исполнитель завершает принятое исправление',observations='Синтетические данные',
             target='Выдача',delta='Проверить фильтры',progress='После исправления следует выдача',
             audit_plan=[],boundaries={'exceptions':[]})
    edge(m,'ok','start','task')
    edge(m,'deliver','task','end',settled=['replace'])
    for denied, key in enumerate(('delay','reject')):
        ident = list(source['handlers'])[denied]
        record = fixture['persist'](True,False,denied)
        s = key+'Stored'
        m['states'][s] = state('Сохранён запрет' if denied else 'Сохранена ошибка')
        edge(m,key,'start',s)
        filters = [dict(id='first',when={'started':[False]},refs=['dispatch.py:16:17']),
                   dict(id='review',when={'complete':[True]},refs=['dispatch.py:18:19'])]
        if fixed:
            filters.append(dict(id='replace',when={'phase':['waiting','rejected']},refs=['dispatch.py:20:21']))
        for f in filters:
            f.update(reader='select',path=[key+'Assign'],action='assign',recipient='Исполнитель')
        if fixture['select'](record,fixed):
            edge(m,key+'Assign',s,'task',operation='assign')
        refs = [ident.split('#')[0]]
        m['audit_plan'].append(dict(kind='exceptions',id=ident,refs=refs,record=record,
                                    filters=[f['id'] for f in filters]))
        m['boundaries']['exceptions'].append(dict(id=ident,record=record,refs=refs,scope='Весь select',
            filters=filters,start='start',path=[key],debt='replace',permanent=bool(denied)))
    m['demo']=['reject']+(['rejectAssign','deliver'] if fixed else [])
    m['exclude_future']={'delay':dict(reason='Временная причина устранена',risk='Новый сбой')}
    return m


def run(m, name=None):
    if output and name:
        (output/(name+'.json')).write_text(json.dumps([m],ensure_ascii=False,indent=2))
    return analyze(m, assets, source)[0]


bad, good = run(model(False),'before'), run(model(True),'after')
assert bad['preflight']['summary']=={'blocked':2} and good['preflight']['summary']=={'traced':2}
compare = runpy.run_path(str(here/'compare.py'))['compare']
assert not any(compare(bad,bad).values())
changes = compare(bad,good)['followup_changes']
assert len(changes)==2 and all(r['before']=='blocked' and r['after']=='traced' for r in changes)
for trace in bad['boundaries']['continuations']:
    assert trace['state'] in bad['suffix']['no_path'] and not trace['progress']['can']
    assert [f['fields'] for f in trace['inputs']['filters']]==[['started'],['complete']]
    assert all(f['shared_fields'] for f in trace['inputs']['filters'])
for trace in good['boundaries']['continuations']:
    assert trace['progress']['must'] and trace['actions'][0]['accepted']
print('OK кандидат записи → читатели → два отказа отбора → назначение после исправления')

m = model(True)
m['audit_plan'].pop()
m['boundaries']['exceptions'].pop()
assert run(m)['preflight']['summary']['unreviewed']==1
item = dict(kind='exceptions',id=list(source['handlers'])[1],refs=['dispatch.py:11:12'],open='Кто выбирает запись после перезапуска?')
m['audit_plan'].append(item)
assert run(m)['preflight']['summary']['open']==1
del item['open']
item.update(exclude=True,basis='Контроль с запрещённым входом вне выбранной области')
assert run(m)['preflight']['summary']['excluded']==1
del item['basis']
assert run(m)['preflight']['summary']['incomplete']==1
print('OK пробел, открытая граница, исключение с основанием и без него')

m = model(True)
m['exclude_future']['reject'] = m['exclude_future']['delay']
assert run(m)['preflight']['summary']['incomplete']==1
m = model(True)
m['exclude_future']['delayAssign'] = m['exclude_future']['delay']
assert not run(m)['boundaries']['continuations'][0]['progress']['can']
print('OK не теряется прошлое, обнаружено исключение постоянного последствия или подхвата')

for variant in ('initial','changed'):
    for action in ('reread','assign'):
        m = model(True)
        m['states']['adapt'] = state('Адаптация')
        m['states']['refused'] = state('Окончательный отказ')
        edge(m,'fail','start','adapt',failure='refused')
        edge(m,'repeat','adapt','refused',failure='refused')
        edge(m,'next','refused','refused' if action=='reread' else 'task',operation=action)
        m['audit_plan'].append(dict(kind='retries',id='delivery',variant=variant,refs=['dispatch.py:1:1']))
        row = dict(id='delivery',variant=variant,start='start',path=['fail','repeat'],available=True,
                   permitted=True,repeat_safe=True,next=['next'],recipient='Оператор',
                   refs=['dispatch.py:1:1'],stable='Других способов адаптации нет')
        m['boundaries']['retries']=[row]
        def last():
            return run(m)['boundaries']['continuations'][-1]
        assert last()['status']==('blocked' if action=='reread' else 'traced')
        row['permitted']=False
        assert last()['status']=='unknown' and 'разрешение' in last()['unknown'][0]['reason']
        row.update(permitted=True,repeat_safe=False)
        assert last()['status']=='unknown' and 'небезопасен' in last()['unknown'][0]['reason']
        row['outcome']='pending'
        assert last()['status']=='unknown'
        m['edges']['next'].update(operation='reconcile',dst='task')
        assert last()['status']=='traced'
print('OK оба варианта, повтор после адаптации, отказ, согласие и безопасность разделены')

m = model(True)
m['states']['task'].update(delivered=True,receipt='Принято',done=['Приём'],owed=[],background=['cleanup'])
m['edges']['deliver']['background_settled']=['cleanup']
for key in ('ok','delayAssign','rejectAssign'):
    m['edges'][key]['settled']=['replace']
edge(m,'wait','task','task')
d = run(m)
assert 'task' in d['must'] and 'task' not in d['drained']
del m['edges']['wait'],m['states']['task']['events']['wait']
assert 'task' in run(m)['drained']
print('OK выдача сохраняется при необязательном завершении фоновой работы')
