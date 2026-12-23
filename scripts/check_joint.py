"""Offline cross-checks. Only the packaged, in-memory printshop fixture executes."""
from pathlib import Path
from copy import deepcopy
import argparse
import json
import runpy
import tempfile

here=Path(__file__).resolve().parent
assets=here.parent/'assets'
def module(name):
    return runpy.run_path(str(here/(name+'.py')))

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--examples',type=Path)
output=parser.parse_args().examples
if output:
    output.mkdir(parents=True,exist_ok=False)

def save(name,value):
    if output:
        (output/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')

analyze=module('build')['analyze']
compare=module('compare')['compare']
shop=runpy.run_path(str(assets/'printshop.py'))
scan=module('dependencies')['discover'](assets,['printshop.py'])
scan['inventory']=module('inventory')['scan'](assets,['printshop.py'])
save('scope',scan)
with tempfile.TemporaryDirectory() as tmp:
    file=Path(tmp)/'scan.json'
    file.write_text(json.dumps(scan))
    source=module('followup')['load_scans']([file])
key,=source['handlers']
refs=['printshop.py:1:2']
write=['printshop.py:6:10']
record=shop['save']()
assert shop['tick'](record) and not shop['recover'](record,['a','a']) and shop['recover'](record,['a','b'])
control=dict(recipient='reader',requirements_source='Teaching order, lines 1 and 2',
    parts={'proof':dict(basis='Proof copy',refs=refs),'index':dict(basis='Index',refs=refs)},
    facts={'title':dict(version='b',value='Tides',refs=refs,outputs=['proof','index'])},
    mechanisms={'resume':dict(key=['exceptions',key,'started'],refs=write,basis='Output of save',
        wake_refs=['printshop.py:29:30'],trigger={'event':'timeout'},operation='assign',recipient='editor',
        record=record,conditions={
            'first':dict(reader='select',when={'started':[False]}),
            'ready':dict(reader='select',when={'finished':[True]}),
            'fix':dict(reader='select',when={'started':[True],'finished':[False]})})})
save('basis',{'edition':control})


def state(text):
    return dict(actions=[text],done=[],stage='Печать',events={},owner='Мастер',wake='Обход',
        owed=['copy'],checks={'Заголовок':True},tip=[text,'Текст','Редакция','Оттиск','Мастер'])


def edge(m,k,s,t,**kwargs):
    m['states'][s]['events'][k]=['yes']
    e=dict(src=s,dst=t,event=k,label=k,priority=0,cases=['yes'],actor='Мастер',guard=k,
           action=k,effect=t,proof='Учебный пример',recovery='Обход',safe=True,handoff=True,
           settled=[],refs=refs)
    e.update(kwargs)
    m['edges'][k]=e


def model():
    m=dict(title='Проверка издания',intent='edition',version='Упражнение',scope='Один тираж',
        goal='Принят оттиск с указателем',human='Заказ',limits='Упрощённая разметка',
        observations='Локальный контроль',target='Выдача',delta='Проверить перезапуск',
        coverage='Один вид отказа',basis='Конечные классы',progress='После исправления следует выдача',
        states=dict(start=state('Заказ'),saved=state('Сохранено'),work=state('Назначено'),
            end=dict(state('Выдано'),stage='',done=['Печать'],terminal='goal',receipt='Принято',
                owed=[],version='b',access='recipient',recipient='reader',delivery_versions={'proof':'b','index':'b'})),
        edges={},starts=['start'],stages=['Печать'],invariants=['Заголовок'],demo=['timeout','assign','give'],
        required_parts=['proof','index'],audit_plan=[],boundaries={'artifacts':[]})
    edge(m,'timeout','start','saved',refs=write,role='failure')
    edge(m,'assign','saved','work',operation='assign',recipient='editor',refs=['printshop.py:17:22'],
         accept_refs=['printshop.py:25:26'],mechanism='repair',role='recovery')
    edge(m,'give','work','end',settled=['copy'])
    row=dict(started=True,finished=False,cells=[None],checksum='saved')
    rules=[dict(id=name,reader='select',refs=['printshop.py:17:22'],when=when,require_condition=True,
             action='assign',path=['assign'],recipient='editor') for name,when in (
                 ('first',{'started':[False]}),('ready',{'finished':[True]}),
                 ('fix',{'started':[True],'finished':[False]}))]
    m['audit_plan'].append(dict(kind='exceptions',id=key,variant='started',record=deepcopy(row),
                                filters=['first','ready','fix'],refs=write))
    m['required_cases']=[dict(kind='exceptions',id=key,variants=['started'],refs=write,
        samples=dict(started=dict(path=['timeout'],record=deepcopy(row))))]
    m['boundaries']['exceptions']=[dict(id=key,variant='started',record=row,start='start',path=['timeout'],
        scope='select',refs=write,filters=rules,independent_wake=True,debt='copy')]
    for part in ('index','proof'):
        m['audit_plan'].append(dict(kind='artifacts',id=part,refs=refs))
        m['boundaries']['artifacts'].append(dict(id=part,refs=refs,version='b',start='work',path=['give'],
            expected='Tides',observed='Tides',recipient='reader',fact='title',recovery='not_applicable',basis='Сверка'))
    m['refinement']=dict(id='order',entries=['start'],exits=[],basis='Проверка графа',children=[
        dict(id=s,state=s,basis='Учебный шаг',outcomes=steps) for s,steps in [
            ('start',{'timeout':['saved','saved']}),('saved',{'assign':['work','work']}),
            ('work',{'give':['end','end']}),('end',{})]])
    return m


def run(m,name=None,basis=control,prior=None):
    if name:
        save(name,[m])
    return analyze(m,assets,source,baseline=basis,previous=prior)[0]


def status(d):
    return d['baseline']['mechanisms']['resume']['status']


good=run(model(),'good')
assert good['refinement'] and good['preflight']['handlers']==1 and status(good)=='traced'
assert good['must']==good['reachable']==good['baseline']['must']
assert all(c['status']=='consistent' for c in good['baseline']['claims'])
assert good['coverage_status']=='не установлено'  # fixture has a deliberately partial AST mapping
print('OK дерево, независимая опись, статический scan, путь до реальной учебной приёмки')
m=model()
for saved in (m['audit_plan'][0]['record'],m['required_cases'][0]['samples']['started']['record'],
              m['boundaries']['exceptions'][0]['record']):
    del saved['cells']
bad=run(m,'wrong',prior=good)
assert bad['preflight']['variants'][0]['status']=='matched' and status(bad)=='unverified'
assert bad['losses']['lost_evidence']==['resume']
print('OK общий пропуск поля в разметке обнаружен по отдельной записи с пустой позицией')
for mutation in ('handoff','accept_refs','recipient','independent_wake','condition','trigger'):
    m=model()
    if mutation=='independent_wake':
        m['boundaries']['exceptions'][0][mutation]=False
    elif mutation=='condition':
        m['boundaries']['exceptions'][0]['filters'][0]['when']={'finished':[True]}
    elif mutation=='trigger':
        m['edges']['timeout']['event']='other'
        m['states']['start']['events']={'other':['yes']}
    else:
        m['edges']['assign'].pop(mutation)
    assert status(run(m))!='traced'
print('OK отрицательные контроли входа, отбора, пробуждения, приёмки и адресата')
m=model()
m['required_parts'].append('optional')
d=run(m,'extra')
assert not d['can'] and d['baseline']['must']==good['must']
m=model()
m['exclude_future']={'assign':dict(reason='Проверка',risk='Исчезновение подхвата')}
d=run(m,'cut')
assert d['suffix']['last_exit']=={'saved':['assign']} and d['baseline']['restored']['must']==good['must']
assert 'start' not in d['baseline']['filtered']['can']
print('OK состав цели и возврат ошибочно удалённого последнего выхода')
m=model()
for item in m['boundaries']['artifacts']:
    item.update(observed='Other',expected='Other')
d=run(m,'claims')
assert [r['status'] for r in d['baseline']['claims']]==['contradiction']*2 and len(d['unsafe'])==2
m['boundaries']['artifacts'].pop()
assert any(r['status']=='unverified' for r in run(m)['baseline']['claims'])
print('OK два представления с действующей ссылкой и ложным содержанием, потеря одного пути')
m=model()
m['title']='Смена имени'
m['states']['renamed']=m['states'].pop('saved')
m['edges']['timeout']['dst']=m['edges']['assign']['src']='renamed'
m['refinement']['children'][1]['state']='renamed'
m['refinement']['children'][0]['outcomes']['timeout'][0]='renamed'
assert not run(m,prior=good)['losses'].get('lost_evidence')
del m['required_cases'],m['boundaries'],m['audit_plan']
m['edges']['assign'].pop('mechanism')
d=run(m,'omitted',prior=good)
assert d['losses']['lost_evidence']==['resume'] and 'variants' in d['losses']['reduced_scope']
assert d['losses']['removed_mechanism']==['repair'] and d['warning']
assert not any(compare(good,good).values())
print('OK переименование, частичная разметка и уменьшение охвата при прежних рангах')

# Partial update orders have the same readiness flag. Unchanged parts stay visible.
m=model()
old={'proof':'a','index':'a'}
new={'proof':'b','index':'b'}
for s in ('start','saved','work','end'):
    m['states'][s].update(target_versions=new,active_versions=old,visible_versions=old,ready=False)
m['states']['end'].update(active_versions=new,visible_versions=new,ready=True)
basis=deepcopy(control)
basis['orders']={}
for first,second in [('proof','index'),('index','proof')]:
    shown=dict(old,**{first:'b'})
    m['states'][first]=dict(state('Частичное обновление'),target_versions=new,active_versions=old,
                            visible_versions=shown,ready=False)
    edge(m,first,'work',first)
    edge(m,second+'Last',first,'end',settled=['copy'])
    m['refinement']['children'][2]['outcomes'][first]=[first,first]
    m['refinement']['children'].append(dict(id=first,state=first,basis='Виден один новый элемент',
        outcomes={second+'Last':['end','end']}))
    basis['orders'][first]=dict(start='work',steps=[
        dict(edge=first,state=dict(ready=False,visible_versions=deepcopy(shown),active_versions=old)),
        dict(edge=second+'Last',state=dict(visible_versions=new,ready=True))])
save('version-basis',{'edition':basis})
d=run(m,'versions',basis)
assert d['visibility']['mixed']==['index','proof'] and not any(d['baseline']['orders'].values())
assert len(d['unsafe'])==2 and 'start' not in d['visibility']['mixed']
m['states']['proof']['visible_versions']={'proof':'b'}
d=run(m,'vanished',basis)
assert d['visibility']['gaps'] and d['baseline']['orders']['proof']
for k in ('index','proof'):
    m['states'][k]['visible_versions']=old
assert not run(m)['visibility']['mixed']
print('OK старый согласованный комплект, оба порядка смешения, исчезновение видимой части')

# Distinguish a known parent from an uncertain switch and an exhausted refusal.
def resume(active, candidate, parent, temporary, changed, switched):
    if not temporary:
        return 'correct'
    if switched is None:
        return 'reconcile'
    if switched:
        return 'confirm'
    if changed and parent==active and candidate!=active:
        return 'assign'
    return 'inspect'

assert resume('a','b','a',True,True,False)=='assign'
assert resume('a','b','a',True,True,None)=='reconcile'
assert resume('a','b','a',False,True,False)=='correct'
for cause in ('transient','terminal'):
    m=model()
    for cause_id in ('transient','terminal'):
        edge(m,cause_id,'work','work',mechanism=cause_id,failure=cause_id)
        m['refinement']['children'][2]['outcomes'][cause_id]=['work',cause_id]
    previous=run(m)
    del m['states']['work']['events'][cause],m['edges'][cause]
    del m['refinement']['children'][2]['outcomes'][cause]
    reduced=run(m,prior=previous)
    assert reduced['losses']['removed_mechanism']==[cause]
    assert previous['can']==reduced['can'] and previous['must']==reduced['must']
print('OK временная ошибка после смены настроек, неизвестное переключение и окончательный отказ различены')

more=deepcopy(source)
more['files'].append('other.py')
more['inventory'].append(dict(ref='other.py:1:1',symbol='entry',point='Call@1'))
wide=analyze(model(),assets,more,baseline=control)[0]
narrow=run(model(),prior=wide)
assert narrow['losses']['removed_files']==['other.py'] and 'points' in narrow['losses']['reduced_scope']
assert narrow['coverage_status']=='не установлено'
print('OK сокращение описи исходников при неизменных переходах')
