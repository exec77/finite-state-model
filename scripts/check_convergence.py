"""CLI regression fixtures. Only the small programs created here are run."""
from pathlib import Path
import argparse
from copy import deepcopy
import json
import runpy
import subprocess
import sys
import tempfile

here=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--examples',type=Path)
output=parser.parse_args().examples
tmp=tempfile.TemporaryDirectory()
root=output.resolve() if output else Path(tmp.name).resolve()
if output:
    root.mkdir(exist_ok=False)


def save(name,data):
    path=root/name
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2))
    return path


def invoke(script,*args,status=0):
    p=subprocess.run([sys.executable,'-I',str(here/script),*map(str,args)],
                     text=True,capture_output=True)
    assert p.returncode==status,(p.returncode,p.stdout,p.stderr)
    return p.stdout.strip()


def freeze(label,spec,status=0):
    return invoke('convergence.py',save(label+'.plan',{'music':spec}),root,
                  root/(label+'.json'),status=status)


(root/'order.txt').write_text('Listener needs a chord.\n')
(root/'sound.py').write_text("""moves = {('idle','begin','yes'):'rest',
         ('rest','delay','yes'):'rest',
         ('rest','resume','yes'):'heard'}
clock = {('idle','begin','yes'):'key', ('rest','resume','yes'):'timer'}
def step(state,event):
    return moves[state,event,'yes']
def accept(state):
    return 'chord' if state=='heard' else None
""")
program=runpy.run_path(str(root/'sound.py'))
assert program['accept'](program['step'](program['step']('idle','begin'),'resume'))=='chord'
receipt='sound.py:7:8'
trigger='sound.py:4:4'
spec=dict(origin='source',scope='One note',starts=['idle'],recipient='ear',
    parts={'note':dict(requirement='order.txt:1:1',fact='chord',receipt=receipt,accept='chord')},
    python=dict(file='sound.py',rules='moves',wake='clock'),
    ledger={'idle':dict(path=['score','intro'],kind='owed',owner='player',debt=['note'],
                         reader='sound.py:5:6',record='sound.py:1:1',wake=trigger),
            'rest':dict(path=['score','bar','wait'],kind='owed',owner='player',debt=['note'],
                         reader='sound.py:5:6',record='sound.py:2:2',wake=trigger),
            'heard':dict(path=['score','bar','finish'],kind='success')},
    branches=[dict(key=[s,e,'yes'],dst=t,role=role,actor='player',effect=t,recipient=who,
                   ref=f'sound.py:{i}:{i}',accept_ref=receipt if who=='ear' else 'sound.py:5:6')
              for i,(s,e,t,role,who) in enumerate([
                  ('idle','begin','rest','legal','player'),('rest','delay','rest','failure','player'),
                  ('rest','resume','heard','legal','ear')],1)],
    positive=[dict(start='idle',steps=[['begin','yes','rest'],['resume','yes','heard']],basis='One beat')])
for row in spec['ledger'].values():
    row['rights']='listen'
for b in spec['branches']:
    b.update(boundary='atomic',basis='Single in-memory lookup')
token=freeze('controls',spec)
assert len(token)==64


def node(s,record):
    return dict(rights='listen',actions=[s],tip=[s]*5,events={},owner='player',owed=['note'],wake='clock',
                wake_ref=trigger,reader_ref='sound.py:5:6',record_ref=record,
                stage='music',done=[],checks={'volume':True})


m=dict(title='Music',intent='music',controls_id=token,version='1',scope='score',human='begin',goal='heard',
       limits='finite',observations='test',target='end',delta='none',coverage='beat',basis='finite',progress='tick',
       starts=['idle'],demo=['begin','resume'],required_parts=['note'],stages=['music'],invariants=['volume'],
       states=dict(idle=node('idle','sound.py:1:1'),rest=node('rest','sound.py:2:2'),heard=node('heard',receipt)),
       inventory=[],edges={},exclude_future=dict(delay=dict(reason='clock restored',risk='next delay')))
m['states']['heard'].update(done=['music'],stage='',terminal='goal',owed=[],recipient='ear',access='recipient',
    version='1',receipt='heard',delivery_versions={'note':'1'},accepted={'note':dict(observed='chord',ref=receipt)})
for i,(s,k,t) in enumerate([('idle','begin','rest'),('rest','delay','rest'),('rest','resume','heard')],1):
    ref=f'sound.py:{i}:{i}'
    m['states'][s]['events'][k]=['yes']
    m['edges'][k]=dict(src=s,dst=t,event=k,label=k,priority=0,cases=['yes'],actor='player',guard=k,action=k,
        role='failure' if k=='delay' else 'legal',effect=t,proof='bench',recovery='tick',safe=True,handoff=True,
        refs=[ref],recipient='ear' if t=='heard' else 'player',accept_refs=[receipt if t=='heard' else 'sound.py:5:6'],
        settled=['note'] if t=='heard' else [])
    m['inventory'].append(dict(ref=ref,symbol='moves',point=k,outcomes=['yes'],seen=['yes'],links={'yes':[k]},
        condition=k,applies='bench',basis='entry',effect=t,next=t,category='other_evidence'))
m['refinement']=dict(id='score',basis='all',entries=['idle'],exits=[],children=[
    dict(id='intro',basis='start',state='idle',outcomes=dict(begin=['rest','rest'])),
    dict(id='bar',basis='time',entries=['rest'],exits=[],children=[
        dict(id='wait',basis='beat',state='rest',outcomes=dict(delay=['rest','rest'],resume=['heard','heard'])),
        dict(id='finish',basis='listener',state='heard',outcomes={})])])


def build(name,model,controls='controls',status=2):
    opts=[] if controls is None else ['--graph-only'] if controls=='partial' else ['--controls',root/(controls+'.json')]
    invoke('build.py',save(name+'.model',[model]),root,root/name,*opts,status=status)
    result=json.loads((root/name/'analysis.json').read_text())[0]
    assert result['audit_status']==('incomplete' if status else 'graph_only' if controls=='partial' else 'checked_scope')
    print('OK',name)
    return result


r=build('full',m,status=0)
assert len(r['can'])==3 and len(r['must'])==1 and len(r['suffix']['must'])==3
assert r['convergence']['strict']['example']['reason']=='цикл' and r['convergence']['conditional']['obligations_must']
build('omitted',m,None)
build('partial',m,'partial',0)
save('empty.json',{})
build('blank',m,'empty')
save('echo.json',{'music':m})
build('circular',m,'echo')
fake=deepcopy(spec)
fake['origin']='graph'
assert 'до графа' in freeze('derived',fake,2)
shallow=deepcopy(m)
del shallow['edges']['delay'],shallow['states']['rest']['events']['delay'],shallow['exclude_future']
del shallow['refinement']['children'][1]['children'][0]['outcomes']['delay']
shallow['inventory'].pop(1)
r=build('deep',shallow)
assert r['must']==r['reachable'] and any('delay' in x for x in r['independent_controls']['findings'])
lost=deepcopy(m)
lost['exclude_future']['resume']=dict(reason='test',risk='lost')
assert build('cut',lost)['suffix']['last_exit']
bad=deepcopy(m)
bad['states']['heard']['accepted']['note']['observed']='silence'
build('falseReceipt',bad)
bad=deepcopy(m)
bad['states']['rest']['owner']='nobody'
build('debt',bad)
bad=deepcopy(m)
bad['refinement']['children'][1]['remaining']=['unknown concurrency']
build('open',bad)
bad=deepcopy(spec)
bad['branches'].pop()
assert 'рабочий исход' in freeze('missing',bad,2)
bad=deepcopy(m)
bad['states']['heard']['terminal']='stop'
assert not build('stop',bad)['must']
(root/'order.txt').write_text('Listener needs a chord. Changed.\n')
build('drift',m)
(root/'order.txt').write_text('Listener needs a chord.\n')

# Independent non-table implementation, reviewed as plain source.
import shutil
js="""function move(s, e) {
  if (s==='belt' && e==='divert') return 'bin'
  if (s==='bin' && e==='busy') return 'bin'
  if (s==='bin' && e==='weigh') return 'scale'
  throw Error('unavailable')
}
const tick = s => move(s,'weigh')
const receipt = s => s==='scale' ? 'parcel' : null
"""
(root/'sort.js').write_text(js)
(root/'job.txt').write_text('The sorter must accept the parcel.')
if shutil.which('node'):
    subprocess.run(['node','-e',js+"if(receipt(tick(move('belt','divert')))!=='parcel') process.exit(1)"],check=True)
sort=dict(origin='source',scope='One parcel',starts=['belt'],recipient='scale',
    files=['sort.js'],context=[dict(ref='sort.js:1:1',basis='entry'),
        dict(ref='sort.js:5:7',basis='outside declared events, helper and timer')],
    parts={'weight':dict(requirement='job.txt:1:1',fact='parcel',receipt='sort.js:8:8',accept='parcel')},
    ledger={s:dict(path=['line',s],kind='owed',owner='sorter',debt=['weight'],
                   reader='sort.js:1:4',wake='sort.js:7:7',record='sort.js:2:4') for s in ('belt','bin')},
    branches=[dict(key=[s,e,'yes'],dst=t,ref=f'sort.js:{i}:{i}',accept_ref='sort.js:8:8',
                   role='legal',actor='sorter',recipient='scale',effect=t)
              for i,(s,e,t) in enumerate([('belt','divert','bin'),('bin','busy','bin'),('bin','weigh','scale')],2)],
    positive=[dict(start='bin',basis='available',steps=[['weigh','yes','scale']])])
sort['ledger']['scale']=dict(path=['line','scale'],kind='success')
for row in sort['ledger'].values():
    row['rights']='operator'
for b in sort['branches']:
    b.update(boundary='atomic',basis='Pure function, no persistent changes')
sort_token=freeze('sort',sort)
assert len(sort_token)==64
sort['branches'].pop(1)
assert 'диапазонов' in freeze('hidden',sort,2)
print('OK missing source range before graph')
sort['branches'].pop()
assert 'рабочий исход' in freeze('noWeigh',sort,2)
print('OK failed positive path before graph')
original=(root/'sound.py').read_text()
(root/'sound.py').write_text(original.replace(", ('rest','resume','yes'):'timer'",''))
assert 'нет независимого запуска' in freeze('silent',spec,2)
(root/'sound.py').write_text(original)
print('OK lost timer before graph')

check=deepcopy(spec)
check['branches'][0]['boundary']='write'
assert 'empty' in freeze('noRestart',check,2)
print('OK unresolved crash and restart windows')
bad=deepcopy(m)
bad['states']['heard']['rights']='revoked'
build('rights',bad)

line=dict(title='Parcel',intent='music',controls_id=sort_token,version='1',scope='sort',human='load',goal='weigh',
          limits='one parcel',observations='test',target='scale',delta='none',coverage='sorter',basis='finite',
          progress='move',starts=['belt'],demo=['divert','weigh'],required_parts=['weight'],stages=['sort'],
          invariants=['intact'],states={},edges={},inventory=[],
          refinement=dict(id='line',entries=['belt'],exits=[],basis='line',children=[]))
for state in ('belt','bin','scale'):
    n=dict(actions=[state],tip=[state]*5,rights='operator',events={},owner='sorter',owed=['weight'],wake='tick',
           wake_ref='sort.js:7:7',reader_ref='sort.js:1:4',record_ref='sort.js:2:4',
           stage='sort',done=[],checks={'intact':True})
    line['states'][state]=n
    leaf=dict(id=state,state=state,basis='pure lookup',outcomes={})
    line['refinement']['children'].append(leaf)
    if state=='scale':
        n.update(done=['sort'],stage='',terminal='goal',owed=[],recipient='scale',access='recipient',
                 version='1',receipt='accepted',delivery_versions={'weight':'1'},
                 accepted={'weight':dict(observed='parcel',ref='sort.js:8:8')})
    for src,k,t,j in [('belt','divert','bin',2),('bin','busy','bin',3),('bin','weigh','scale',4)]:
        if src!=state:
            continue
        ref=f'sort.js:{j}:{j}'
        leaf['outcomes'][k]=[t,t]
        n['events'][k]=['yes']
        line['edges'][k]=dict(src=state,dst=t,event=k,label=k,priority=0,cases=['yes'],actor='sorter',guard=k,
            action=k,role='legal',effect=t,proof='bench',recovery='tick',safe=True,handoff=True,
            refs=[ref],recipient='scale',accept_refs=['sort.js:8:8'],settled=['weight'] if t=='scale' else [])
        line['inventory'].append(dict(ref=ref,symbol='move',point=k,outcomes=['yes'],seen=['yes'],links={'yes':[k]},
            condition=k,applies='bench',basis='case',effect=t,next=t,category='other_evidence'))
assert len(build('portable',line,'sort',0)['must'])==1
line['edges']['weigh']['recipient']='other'
build('wrongRecipient',line,'sort')

other=deepcopy(spec)
other['alternatives']={'longer':dict(states=['encore'],basis='extra disputed note')}
case=deepcopy(m)
case['controls_id']=freeze('alternatives',other)
assert not build('unclear',case,'alternatives')['goal_sensitivity']['longer']['can']
