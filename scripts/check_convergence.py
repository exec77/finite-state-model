"""Only generated, self-contained teaching fixtures execute."""
from pathlib import Path
import tempfile
import runpy
import json
import sys
from copy import deepcopy

here = Path(__file__).resolve().parent
engine = runpy.run_path(str(here/'build.py'))
inspect = runpy.run_path(str(here/'convergence.py'))['inspect']
tmp = tempfile.TemporaryDirectory()
root = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(tmp.name).resolve()
if len(sys.argv)>1:
    root.mkdir(exist_ok=False)
source = """def step(state, event, case):
    return moves.get((state,event,case),state)

def ready(state):
    return [k for k in clocks if k[0]==state and k in moves]
"""


def fixture(name, rules, clocks):
    body = 'moves = '+repr(rules)+'\nclocks = '+repr(clocks)+'\n'+source
    (root/name).write_text(body)
    return runpy.run_path(str(root/name))


def contract(name, first, mid, last, action, actor):
    return dict(file=name,rules='moves',wake='clocks',starts=[first],source='Bench specification',
        recipient=actor, targets={'normal':dict(states=[last],basis='Sensor at destination')},
        ledger={s:dict(kind='owed',owner=actor,record=s,reader='ready',acceptance=last)
                for s in (first,mid)} | {last:dict(kind='success')},
        positive=[dict(start=mid,basis='Normal operation',steps=[[action,'ok',last]])])


def kinds(data):
    return {f['kind'] for f in data['findings']}


# A conveyor retains a parcel when the gate refuses it. An alternative route is legal.
a=('belt','divert','full')
b=('bin','weigh','ok')
x=('belt','pass','ok')
spec=contract('belt.py','belt','bin','scale','weigh','sorter')
belt=fixture('belt.py',{a:'bin',x:'scale'},{x:'motor'})
assert belt['step'](*a)=='bin' and not belt['ready']('bin')
bad=inspect(spec,root,engine)
assert kinds(bad)=={'dead_end','control_missing'} and bad['findings'][0]['prefix']==[a]
print('OK missing branch before graph')
belt=fixture('belt.py',{a:'bin',x:'scale',b:'scale'},{a:'motor',x:'motor',b:'timer'})
assert belt['step'](*belt['ready']('bin')[0])=='scale'
assert not kinds(inspect(spec,root,engine))
print('OK legal refusal and recovery')

# A musical sequencer can move by hand but needs its own clock to finish a rest.
c=('note','beat','ok')
d=('rest','resume','ok')
seq=contract('score.py','note','rest','end','resume','clock')
rules={c:'rest',d:'end'}
clock={c:'pulse'}
player=fixture('score.py',rules,clock)
assert player['step'](*d)=='end' and not player['ready']('rest')
silent=inspect(seq,root,engine)
assert kinds(silent)=={'silent'} and silent['targets']['normal']['lost_if_silent']==['note','rest']
clock[d]='pulse'
player=fixture('score.py',rules,clock)
assert player['ready']('rest')==[d] and not kinds(inspect(seq,root,engine))
print('OK missing autonomous signal and repair')
loop=('rest','delay','busy')
rules[loop]='rest'
clock[loop]='pulse'
fixture('score.py',rules,clock)
assert set(inspect(seq,root,engine)['targets']['normal']['residual'])=={'note','rest'}
print('OK independent cycle with exit')


def state(s):
    return dict(actions=[s],done=[],stage='music',events={},owner='clock',wake='tick',
                owed=['play'],checks={'tempo':True},tip=[s]*5)


m=dict(title='Music',version='1',scope='score',goal='end',human='start',limits='two beats',
       observations='test',target='end',delta='none',coverage='clock',basis='finite',progress='beats',
       states={s:state(s) for s in seq['ledger']},starts=['note'],stages=['music'],invariants=['tempo'],
       edges={},demo=['beat','resume'],exclude_future={'delay':dict(reason='clock restored',risk='new delay')})
m['states']['end'].update(stage='',done=['music'],terminal='goal',receipt='heard',owed=[])
for (s,event,case),t in rules.items():
    m['states'][s]['events'][event]=[case]
    m['edges'][event]=dict(src=s,dst=t,event=event,label=event,priority=0,cases=[case],actor='clock',
        guard=case,action=event,effect=t,proof='bench',recovery='tick',safe=True,handoff=True,
        role='failure' if event=='delay' else 'legal',settled=['play'] if t=='end' else [],refs=['score.py:1:2'])


def analyze(model, basis=seq):
    return engine['analyze'](model,root,contract=basis)[0]


r=analyze(m)
assert not kinds(r['independent_controls'])
assert r['convergence']['strict']['example']['reason']=='цикл'
assert r['convergence']['conditional']['all_must'] and len(r['can'])==3 and len(r['must'])==1
print('OK strict vs conditional convergence')
omit=deepcopy(m)
del omit['edges']['resume'],omit['states']['rest']['events']['resume']
omit['demo']=['beat','delay']
r=analyze(omit)
assert 'missing_edge' in kinds(r['independent_controls']) and r['suffix']['last_exit']=={'rest':['delay']}
assert r['convergence']['conditional']['example']['reason']=='тупик'
print('OK missing positive continuation after filtering')
short=deepcopy(m)
short.pop('exclude_future')
del short['edges']['delay'],short['states']['rest']['events']['delay']
r=analyze(short)
assert r['convergence']['strict']['all_must'] and r['warning'] and 'missing_edge' in kinds(r['independent_controls'])
print('OK collapsed loop falsely promises convergence')
other=deepcopy(seq)
other['targets']['extended']=dict(states=['encore'],basis='disputed')
r=analyze(m,other)['independent_controls']
assert 'goal_review' in kinds(r) and not r['targets']['extended']['can'] and r['targets']['normal']['can']
print('OK disputed target')
for name,value in [('controls',{'Music':seq}),('model',[m]),('omitted',[omit])]:
    (root/(name+'.json')).write_text(json.dumps(value,indent=2))
annotated=deepcopy(seq)
del annotated['file'],annotated['rules'],annotated['wake']
annotated['branches']=[dict(key=k,dst=t,ref='score.py:1:1',trigger=clock[k],wake_ref='score.py:2:2')
                       for k,t in rules.items()]
assert analyze(m,annotated)['independent_controls']['origin']=='annotated'
assert 'missing_edge' in kinds(analyze(omit,annotated)['independent_controls'])
phantom=deepcopy(annotated)
phantom['branches'].pop()
assert 'unsupported_edge' in kinds(analyze(m,phantom)['independent_controls'])
print('OK portable evidence and reverse check')
for expr in ["{('a','b','c'):'d',('a','b','c'):'e'}", 'create()']:
    (root/'unknown.py').write_text('raise RuntimeError()\nmoves = '+expr+'\nclocks = {}')
    try:
        inspect(dict(seq,file='unknown.py'),root,engine)
    except ValueError:
        continue
    raise AssertionError(expr)
print('OK dynamic and duplicate tables rejected without import')

cut=deepcopy(m)
cut['exclude_future']['resume']=dict(reason='test',risk='loses positive control')
assert 'positive_filtered' in kinds(analyze(cut)['independent_controls'])
print('OK lawful positive branch filtered out')
cancel=deepcopy(m)
cancel['states']['end']['terminal']='stop'
r=engine['analyze'](cancel,root)[0]
assert not r['must'] and r['convergence']['conditional']['example']['reason']=='остановка'
paused=deepcopy(seq)
paused['ledger']['rest']['kind']='pause'
assert 'rest' in analyze(m,paused)['convergence']['strict']['outstanding']
print('OK cancellation and pause')
