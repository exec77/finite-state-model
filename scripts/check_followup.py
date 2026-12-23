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
            f.update(reader='select',require_condition=True,path=[key+'Assign'],action='assign',recipient='Исполнитель')
        if fixture['select'](record,fixed):
            edge(m,key+'Assign',s,'task',operation='assign')
        refs = [ident.split('#')[0]]
        m['audit_plan'].append(dict(kind='exceptions',id=ident,refs=refs,record=record,
                                    filters=[f['id'] for f in filters]))
        m['boundaries']['exceptions'].append(dict(id=ident,record=record,refs=refs,scope='Весь select',
            filters=filters,start='start',path=[key],independent_wake=True,
            continuity=dict(identity='ticket',worker='worker',prior='sample'),debt='replace',permanent=bool(denied)))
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

assert all(x['risk']=='retained_unassigned' for x in bad['preflight']['limits'])
assert not good['preflight']['limits']
assert all(r['unlinked_conditions']=={'phase':1} for r in bad['preflight']['followup'])
assert all(not r['unlinked_conditions'] for r in good['preflight']['followup'])
assert all(f['condition_refs'] for t in good['boundaries']['continuations'] for f in t['inputs']['filters'])
m = model(True)
m['audit_plan'].clear()
m['boundaries']['exceptions'].clear()
pending = run(m)['preflight']['followup']
assert all(r['risk']=='retention_candidate' and r['candidate_counts']['complete'] for r in pending)
m = model(True)
m['boundaries']['exceptions'][0]['filters'][0]['reader']='other'
assert run(m)['preflight']['summary']['incomplete']==1
m = model(False)
m['boundaries']['exceptions'][0]['continuity']['prior']='different'
assert not run(m)['boundaries']['continuations'][0]['retained_unassigned']
print('OK кандидат, точный читатель, иной ID и прежний ID без исполнителя')

m = model(True)
m['required_cases'] = [dict(kind='transfers',id=k,variants=['create'],refs=['dispatch.py:1:1'])
                       for k in ('reserve','notify')]
m['required_cases'].append(dict(kind='exceptions',id=m['audit_plan'][0]['id'],
    variants=['temporary','no_result','invalid_result'],refs=['dispatch.py:9:10']))
m['required_cases'].append(dict(kind='retries',id='parse',variants=['entry','edit'],refs=['dispatch.py:1:1']))
def missing_cases():
    return [g for g in run(m)['preflight']['gaps'] if 'вариант вне плана' in g]
assert len(missing_cases())==7
for req in m['required_cases']:
    for variant in req['variants']:
        m['audit_plan'].append(dict(kind=req['kind'],id=req['id'],variant=variant,refs=req['refs'],
                                    open='Нужно установить достижимость входа'))
assert not missing_cases() and run(m)['preflight']['summary']['open']==7
print('OK независимые эффекты, исходы до и после формирования результата и вызывающие пути')

def recover_parts(record, accepted):
    if 'partial' not in record:
        return 'request'
    usable = {v for v in record['partial'] if v}
    return 'restore' if len(usable | set(accepted)) >= 2 else 'request'

m = model(True)
case, plan = m['boundaries']['exceptions'][0], m['audit_plan'][0]
plan['absent_fields'] = ['partial']
assert recover_parts(case['record'],['a','b'])=='request'
case['record']['partial']=[None,None]
assert run(m)['preflight']['summary']['incomplete']==1
del plan['absent_fields']
plan['record']['partial']=[None,None]
assert recover_parts(case['record'],['a','a'])=='request'
assert recover_parts(case['record'],['a','b'])=='restore'
assert run(m)['preflight']['summary']=={'traced':2}
print('OK нет поля, пустые позиции, совпадающие или разные принятые факты')

for fixed in (False,True):
    m = model(True)
    case = m['boundaries']['exceptions'][0]
    case['independent_wake'] = fixed
    if not fixed:
        del m['edges']['delayAssign'],m['states']['delayStored']['events']['delayAssign']
    d = run(m)
    assert ('delayStored' in d['suffix']['can']) == fixed
    assert (d['boundaries']['continuations'][0]['status']=='traced') == fixed
print('OK после временного расхождения потерян или сохранён единственный запуск сверки')

def usable(receipt, request, allowed):
    return allowed and all(receipt[k]==request[k] for k in ('owner','version','request'))

ticket = dict(owner='u',version=1,request='a')
assert usable(ticket,dict(ticket),True)
assert not usable(ticket,ticket,False)
for key in ticket:
    assert not usable(ticket,dict(ticket,**{key:'other'}),True)
for reuse in (False,True):
    m = model(True)
    m['states']['late']=state('Ответ после закрытия окна')
    edge(m,'timeout','start','late')
    next_request = ticket if reuse else dict(ticket,request='b')
    edge(m,'open','late','task' if usable(ticket,next_request,True) else 'late')
    d = run(m)
    assert ('late' in d['must'])==reuse and ('late' in d['no_path'])!=reuse
print('OK общая квитанция или раздельные запросы, права, получатель и версия')

# Compare against a separately specified input, not a copy of the handler's output.
import hashlib
m = model(True)
req = dict(kind='exceptions',id=list(source['handlers'])[0],variants=['started'],
           refs=['dispatch.py:9:10'],config={'dispatch.py':hashlib.sha256((assets/'dispatch.py').read_bytes()).hexdigest()},
           samples={'started':dict(path=['delay'],steps={'delay':{'event':'delay'}},
                                   continuation=dict(operation='assign',recipient='Исполнитель',path=['delayAssign']),
                                   record=dict(started=True,complete=False,phase='waiting'))})
m['required_cases']=[req]
m['audit_plan'][0]['variant']=m['boundaries']['exceptions'][0]['variant']='started'
control = run(m,'sample')
assert control['preflight']['variants'][0]['status']=='matched'
wrong = deepcopy(m)
wrong['boundaries']['exceptions'][0]['filters'][-1]['recipient']='Другой'
assert run(wrong)['preflight']['summary']['incomplete']==1
for mutation in ('other_record','other_path','missing_config','other_step'):
    changed = deepcopy(m)
    if mutation=='other_record':
        changed['boundaries']['exceptions'][0]['record']['started']=False
        changed['audit_plan'][0]['record']['started']=False
    if mutation=='other_path':
        changed['boundaries']['exceptions'][0]['path']=['reject']
    if mutation=='missing_config':
        changed['required_cases'][0]['config']={'missing.cfg':'0'*64}
    if mutation=='other_step':
        changed['edges']['delay']['actor']='other'
        changed['required_cases'][0]['samples']['started']['steps']['delay']['actor']='Диспетчер'
    d=run(changed)
    assert d['preflight']['variants'][0]['status']=='incomplete'
    assert d['preflight']['summary']['incomplete']==1
assert all(limit['first_candidates']['phase']==0 for limit in bad['preflight']['limits'])
print('OK одна запись, подмена входа, шага или конфигурации и открытые чтения')

reduced = deepcopy(m)
del reduced['required_cases']
reduced['audit_plan'].pop(0)
reduced['boundaries']['exceptions'].pop(0)
d = run(reduced,'omitted')
assert d['must']==control['must'] and d['can']==control['can']
for category in ('variants','routes'):
    assert compare(control,d)['removed_'+category]==compare(d,control)['added_'+category]==[
        ['exceptions',req['id'],'started']]
assert not any(compare(control,control).values())
print('OK исчезновение варианта и цепочки при прежних CAN и MUST в обе стороны')

def read_events(order, fixed):
    # A receipt is delivered to its own request only.
    marker, ready, accepted = None, set(), set()
    for verb, request in order:
        if verb=='open':
            marker=request
        if verb=='reply':
            ready.add(request)
            if marker==request:
                marker=None
        if verb=='read' and request in ready and (fixed or marker is None):
            accepted.add(request)
    return accepted

overlap = [('open','a'),('reply','a'),('open','b'),('read','a')]
assert read_events(overlap,False)==set() and read_events(overlap,True)=={'a'}
assert read_events(overlap+[('read','b')],True)=={'a'}
separate = [('open','a'),('read','a'),('reply','a'),('open','b'),('read','b'),('reply','b')]
assert read_events(separate,True)==set()
assert read_events(separate+[('read','b')],True)=={'b'}
print('OK опоздание для одного читателя отдельно от замены маркера вторым')

for fixed in (False,True):
    m=model(True)
    m['required_cases']=[]
    for name in ('new','update'):
        m['states'][name+'First']=state('Первый отказ')
        m['states'][name+'Final']=state('Повторный отказ')
        edge(m,name+'Parse','start',name+'First',failure='format')
        edge(m,name+'Adapt',name+'First',name+'Final',failure='format')
        edge(m,name+'Next',name+'Final','task' if fixed else name+'Final',
             operation='assign' if fixed else 'reread')
        row=dict(id='read',variant=name,start='start',path=[name+'Parse',name+'Adapt'],
                 stable='Повтор после исправления',available=True,permitted=True,next=[name+'Next'],
                 recipient='Приёмщик',refs=['dispatch.py:1:1'])
        m['audit_plan'].append(dict(kind='retries',id='read',variant=name,refs=row['refs']))
        m['boundaries'].setdefault('retries',[]).append(row)
        m['required_cases'].append(dict(kind='retries',id='read',variants=[name],refs=row['refs'],
            samples={name:dict(path=[name+'Parse',name+'Adapt'],failures=['format','format'])}))
    d=run(m)
    assert all(v['status']=='matched' for v in d['preflight']['variants'])
    assert all(t['status']==('traced' if fixed else 'blocked') for t in d['boundaries']['continuations'][-2:])
    m['edges']['updateParse']['failure']=m['edges']['updateAdapt']['failure']='transport'
    assert [v['status'] for v in run(m)['preflight']['variants']]==['matched','incomplete']
print('OK повтор после исправления по каждому входу, подмена разбора транспортом')
