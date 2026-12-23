"""Run only bundled, in-memory controls. Never execute a target project."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import runpy

here=Path(__file__).resolve().parent
assets=here.parent/'assets'
analyze=runpy.run_path(str(here/'build.py'))['analyze']
compare=runpy.run_path(str(here/'compare.py'))['compare']
fixture=runpy.run_path(str(assets/'collection.py'))
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--examples',type=Path)
out=parser.parse_args().examples
if out:
    out.mkdir(parents=True,exist_ok=False)

refs=['collection.py:5:6']
parts={k:dict(basis=v,refs=['collection.py:1:2']) for k,v in
       [('catalogue','Читателю нужен каталог'),('index','Указатель той же редакции')]}
snapshot=fixture['store']()
spec=dict(recipient='reader',parts=parts,mechanisms={'resume-index':dict(
    key=['exceptions','store','started'],refs=refs,basis='Состояние после остановки',
    trigger={'event':'interrupt'},wake_refs=['collection.py:26:27'],
    conditions=dict(first=dict(reader='select',when={'started':[False]}),
                    review=dict(reader='select',when={'complete':[True]}),
                    repair=dict(reader='select',when={'started':[True],'complete':[False]})),record=snapshot,filters=['first','review','repair'],recipient='editor')})
if out:
    (out/'basis.json').write_text(json.dumps({'read':spec},ensure_ascii=False,indent=2))


def node(label):
    return dict(actions=[label],stage='Выдача',done=[],events={},owed=['index'],checks={'Одна редакция':True},
                tip=[label,'Материалы','Права','Каталог','Редактор'],owner='Редактор',wake='Обход')


def model():
    m=dict(title='Выдача каталога',intent='read',version='Учебная',scope='Один читатель',
           human='Запросить каталог',goal='Каталог с указателем',basis='Конечные классы записей',
           coverage='Один обрыв',limits='Проверяется учебный граф',observations='Контроль в памяти',
           target='Получение комплекта',delta='Проверить отбор',progress='После исправления следует выдача',
           starts=['start'],states=dict(start=node('Сборка'),stored=node('Сохранено'),task=node('Исправление'),
           end=dict(node('Получено'),terminal='goal',receipt='Принято',stage='',done=['Выдача'],owed=[],
                    delivery_versions={'catalogue':'v','index':'v'},version='v',access='recipient',recipient='reader')),
           stages=['Выдача'],invariants=['Одна редакция'],required_parts=['catalogue','index'],
           edges={},demo=['interrupt','resume','deliver'])
    for k,s,t in [('interrupt','start','stored'),('resume','stored','task'),('deliver','task','end')]:
        m['states'][s]['events'][k]=['yes']
        m['edges'][k]=dict(src=s,dst=t,event=k,label=k,actor='Редактор',priority=0,safe=True,
             handoff=True,action=k,guard=k,effect=t,proof='Учебная модель',cases=['yes'],
             refs=refs if k=='interrupt' else ['collection.py:14:23'] if k=='resume' else ['collection.py:1:2'],
             recovery='Обход',settled=['index'] if k=='deliver' else [])
    m['edges']['resume'].update(operation='assign',recipient='editor',accept_refs=['collection.py:22:23'],role='recovery')
    record=dict(started=True,complete=False,slots=[None],digest='kept')
    filters=[dict(id=k,when=condition,reader='select',refs=['collection.py:14:19'],action='assign',
                  recipient='editor',path=['resume']) for k,condition in (
        ('first',{'started':[False]}),('review',{'complete':[True]}),('repair',{'started':[True],'complete':[False]}))]
    m['audit_plan']=[dict(kind='exceptions',id='store',variant='started',refs=refs,record=deepcopy(record),
                          filters=[f['id'] for f in filters])]
    m['required_cases']=[dict(kind='exceptions',id='store',variants=['started'],refs=refs,
        samples=dict(started=dict(path=['interrupt'],record=deepcopy(record))))]
    m['boundaries']=dict(exceptions=[dict(id='store',variant='started',refs=refs,start='start',
        path=['interrupt'],record=record,filters=filters,scope='Все ветви отбора',independent_wake=True,debt='index')])
    for part in m['required_parts']:
        m['audit_plan'].append(dict(kind='artifacts',id=part,refs=['collection.py:1:2']))
        m['boundaries'].setdefault('artifacts',[]).append(dict(id=part,fact='edition',version='v',
            recipient='reader',start='task',path=['deliver'],observed='v',expected='v',
            recovery='not_applicable',basis='Отображаемая редакция',refs=['collection.py:1:2']))
    return m


def run(m,name=None,control=spec):
    if out and name:
        (out/(name+'.json')).write_text(json.dumps([m],ensure_ascii=False,indent=2))
    return analyze(m,assets,baseline=control)[0]


def status(d):
    return d['baseline']['mechanisms']['resume-index']['status']


assert fixture['heartbeat'](snapshot)
good=run(model(),'good')
assert not good['warning'] and status(good)=='traced' and good['baseline']['can']==good['must']==good['reachable']
m=model()
m['required_parts'].append('extra')
d=run(m,'extra')
assert not d['can'] and d['baseline']['can']==good['can'] and d['baseline']['extra']==['extra']
m=model()
del m['states']['end']['recipient']
assert not run(m)['baseline']['can']
print('OK состав цели, лишняя часть и права адресата')

m=model()
m['states']['stored'].update(ready=False,visible_versions={'catalogue':'v','index':'old'})
assert run(m)['unsafe']
m['states']['stored']['visible_versions']['index']='v'
assert not run(m)['unsafe']
print('OK видимый набор проверяется до общей готовности')

m=model()
m['exclude_future']={'resume':dict(reason='Проверка чувствительности',risk='Исчезнет восстановление')}
d=run(m,'cut')
assert d['suffix']['last_exit']=={'stored':['resume']} and set(d['suffix']['lost_can'])=={'start','stored'}
assert d['baseline']['restored']['must']==good['must'] and 'start' not in d['baseline']['filtered']['can']
print('OK последний выход, потеря пути и возврат восстановления')

m=model()
for record in (m['audit_plan'][0]['record'],m['boundaries']['exceptions'][0]['record'],
               m['required_cases'][0]['samples']['started']['record']):
    del record['slots']
d=run(m,'mistaken')
assert d['preflight']['variants'][0]['status']=='matched' and status(d)=='unverified'
assert fixture['restore'](snapshot,['x','x'])=='request' and fixture['restore'](snapshot,['x','y'])=='accept'
print('OK одинаковая ошибка трёх описаний обнаружена по отдельной записи с пустой позицией')

for field in ('accept_refs','recipient'):
    m=model()
    del m['edges']['resume'][field]
    assert status(run(m))=='unverified'
m=model()
m['boundaries']['exceptions'][0]['independent_wake']=False
assert status(run(m))=='unverified'
m=model()
m['edges']['interrupt']['event']='other'
m['states']['start']['events']={'other':['yes']}
assert status(run(m))=='unverified'
print('OK потеря инициатора, подмена отказа и отсутствие свидетельства приёмки')

m=model()
m['title']='Другое название'
m['states']['saved']=m['states'].pop('stored')
m['edges']['interrupt']['dst']=m['edges']['resume']['src']='saved'
assert not compare(good,run(m))['lost_evidence']
del m['boundaries'],m['audit_plan'],m['required_cases']
lost=run(m,'omitted')
assert compare(good,lost)['lost_evidence']==['resume-index']
assert compare(good,run(m,control=None))['removed_mechanisms']==['resume-index']
assert not any(compare(good,good).values())
print('OK переименование, утрата разметки и исчезновение механизма')

m=model()
m['boundaries']['exceptions'][0]['filters'][0]['when']={'complete':[True]}
assert status(run(m))=='unverified'
m=model()
m['boundaries']['exceptions'][0]['filters'][2]['when']={'complete':[True]}
assert status(run(m))=='unverified'
print('OK независимая сверка читателя и условий даже при совпадении имён фильтров')

m=model()
facts=deepcopy(spec)
facts['facts']={'edition':dict(value='v',version='v',outputs=['catalogue','index'],refs=['collection.py:1:2'])}
for artifact in m['boundaries']['artifacts']:
    artifact.update(observed='old',expected='old')
d=run(m,control=facts)
assert [c['status'] for c in d['baseline']['claims']]==['contradiction']*2 and len(d['unsafe'])==2
for artifact in m['boundaries']['artifacts']:
    artifact.update(observed='v',expected='v')
assert all(c['status']=='consistent' for c in run(m,control=facts)['baseline']['claims'])
m['boundaries']['artifacts'].pop()
assert run(m,control=facts)['baseline']['claims'][-1]['status']=='unverified'
print('OK верный ID, противоречащий факт, исправление и непрослеженный второй формат')
