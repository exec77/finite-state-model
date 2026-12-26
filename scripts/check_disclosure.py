"""Owned controls. Source predicates, independent expectations and graph declared separately."""
from pathlib import Path
from copy import deepcopy
import json, tempfile, runpy, subprocess, sys
here=Path(__file__).resolve().parent
engine=runpy.run_path(str(here/'build.py'))
module=runpy.run_path(str(here/'disclosure.py'))
base=json.loads((here.parent/'assets/example.json').read_text())[0]
tmp=tempfile.TemporaryDirectory()
root=Path(tmp.name).resolve()
source=root/'valve.py'
source.write_text('def close(pressure):\n    if pressure > 0:\n        return "vent"\n    return "seal"\n')
book=module['extract'](root,['valve.py'])
def row(a,b,event,lines,condition):
    return {'from':a,'to':b,'event':event,'case':'tick','points':lines,
            'condition':condition,'effect':b,'continuation':'read pressure or verify seal',
            'atomic':'single evaluation in the finite domain','progress':'checked by successor ranks'}
spec=book['intents']['valve']=dict(requirement='closed valve',scope='pressure 0 or 1, total reads',
    positive='sensor sealed',near_miss='vented only',starts=['start'],goals=['end'],
    success={'end':{'sealed':True}},outcomes={
    'release':row('start','check','vent',['valve.py:1:line','valve.py:1:FunctionDef@0:entry',
        'valve.py:2:line','valve.py:2:If@4:body','valve.py:3:line','valve.py:3:Return@8:return'],'positive'),
    'seal':row('start','end','seal',['valve.py:2:If@4:else','valve.py:4:line','valve.py:4:Return@4:return'],'zero'),
    'after':row('check','end','seal',['valve.py:4:Return@4:return'],'zero after release'),
    'sealed':dict(row('end',None,None,['valve.py:4:line'],'seal verified'),kind='end',effect='sealed')})
m=deepcopy(base)
m.update(intent='valve',states={k:m['states'][k] for k in ['start','check','end']},
         edges={},demo=['release','after'],invariants=['safe'])
m['states']['end']['sealed']=True
for n in m['states'].values(): n['events']={}; n['checks']={'safe':True}
def add(model,key,a,b,event):
    model['states'][a]['events'][event]=['tick']
    model['edges'][key]=dict(base['edges']['open'],src=a,dst=b,event=event,
        origins=[key],refs=['valve.py:1:4'],settled=['album'] if b=='end' else [])
add(m,'release','start','check','vent')
add(m,'seal','start','end','seal')
add(m,'after','check','end','seal')
def test(model,ledger,prior=None):
    data,report=engine['analyze'](model,root)
    module['apply']([data],[report],ledger,root,{'valve':prior},engine['walk'])
    return data
good=test(m,book)
assert not good['disclosure']['gaps'] and len(good['must'])==3,good['disclosure']
print('OK · independent conditions and full success')
bad=deepcopy(m)
del bad['edges']['seal'],bad['states']['start']['events']['seal']
d=test(bad,book)
assert 'start' in d['must'] and d['disclosure']['strict']['unresolved']==['start']
print('OK · omitted feasible branch despite graph guarantee')
mirror=deepcopy(book)
del mirror['intents']['valve']['outcomes']['seal']
assert '*' in test(bad,mirror)['disclosure']['gaps']
print('OK · simultaneous omission detected by source replay')
wrong=deepcopy(m)
wrong['states']['end']['sealed']=False
assert '*' in test(wrong,book)['disclosure']['gaps']
print('OK · near miss')
sub=deepcopy(book)
sub['intents']['valve']['findings']={'late':'pending'}
assert '*' in test(m,sub)['disclosure']['gaps']
print('OK · finding outside graph')
deep=deepcopy(book)
deep['intents']['valve']['delta']='second inspection'
del deep['intents']['valve']['outcomes']['after']
assert 'start' in test(m,deep,good)['disclosure']['strict']['unresolved']
print('OK · lost outcome at depth')
cycle=deepcopy(m)
add(cycle,'again','check','check','wait')
cycle['exclude_future']={'again':dict(reason='eventually stable',risk='requires environment',**{'class':'failure'})}
out=test(cycle,book)['disclosure']
assert out['strict']['witness']['cycle']==['again'] and not out['strict']['no_path']
assert not out['conditional']['witness'] and 'start' in out['conditional']['unresolved']
print('OK · witness survives open coverage, recovered region retained')
for name,ledger,code in [('known',book,0),('missing',mirror,2),('empty',{},2)]:
    (root/'model').write_text(json.dumps([m]))
    (root/'ledger').write_text(json.dumps(ledger))
    run=subprocess.run([sys.executable,'-I',str(here/'build.py'),str(root/'model'),str(root),str(root/name),
                        '--disclosure',str(root/'ledger')],capture_output=True)
    assert run.returncode==code,(run.stderr,run.stdout)
    print('OK · CLI',name)
# Two independent samples. Either can arrive first. A rejection remains possible
# both before and after the other sample arrives.
pair=deepcopy(m)
pair['states']['other']=deepcopy(pair['states']['check'])
pair['edges']={}
for n in pair['states'].values(): n['events']={}
pair['demo']=['a','b2']
for edge,a,b,event in [('a','start','check','a'),('b','start','other','b'),
                       ('a2','other','end','a'),('b2','check','end','b'),
                       ('reject','start','start','invalid'),('late','check','check','invalid')]:
    add(pair,edge,a,b,event)
(root/'sample.js').write_text('function accept(seen, item) {\n  if (!item.valid) return seen;\n  return seen | item.bit;\n}\n')
ledger=module['extract'](root,['sample.js'])
points=['sample.js:1:line','sample.js:3:line','sample.js:4:line']
ledger['intents']['valve']=dict(spec,requirement='both samples',positive='mask 3',near_miss='mask 1',
    scope='two distinct bits, second may be invalid',orders={'pair':{'from':'start','routes':[['b','a2'],['a','b2'],['a','late']]}},
    outcomes={'a':row('start','check','a',points,'bit 1'),'b':row('start','other','b',points,'bit 2'),
    'a2':row('other','end','a',points,'bit 1'),'b2':row('check','end','b',points,'bit 2'),
    'reject':dict(row('start','start','invalid',['sample.js:2:line'],'invalid'),remaining='both',recurrence='invalid again'),
    'late':dict(row('check','check','invalid',['sample.js:2:line'],'invalid'),remaining='second',recurrence='invalid again'),
    'done':dict(row('end',None,None,points,'mask 3'),kind='end',effect='complete')})
for edge in pair['edges'].values(): edge['refs']=['sample.js:1:4']
both=test(pair,ledger)
assert not both['disclosure']['gaps'] and both['disclosure']['strict']['witness']
print('OK · independent orders and repeatable rejection')
del pair['edges']['late'],pair['states']['check']['events']['invalid']
partial=test(pair,ledger)['disclosure']
assert 'check' in partial['strict']['unresolved'] and any('порядок' in x for x in partial['gaps']['start'])
assert partial['strict']['witness']['cycle']==['reject']
print('OK · missing rejection after partial completion, separate cycle retained')
# Initial hypothesis, then an actual refinement using the archived parent.
coarse=deepcopy(m)
del coarse['states']['check'],coarse['edges']['after']
coarse['edges']['release'].update(dst='end',settled=['album'])
coarse['demo']=['release']
initial=deepcopy(book)
first=initial['intents']['valve']['outcomes']
del first['after']
first['release'].update(to='end',open='what happens after pressure release?')
parent=test(coarse,initial)
assert parent['disclosure']['strict']['unresolved']==['start']
child=deepcopy(m)
child['states']['check']['parent_state']='start'
next_book=deepcopy(book)
next_book['intents']['valve']['delta']='read pressure after release'
items=next_book['intents']['valve']['outcomes']
items['vented']=dict(items.pop('release'),parent='release')
items['after']['parent']='release'
child['edges']['release']['origins']=['vented']
refined=test(child,next_book,parent)['disclosure']
assert not refined['gaps'] and refined['changes']['check']['must']==[True,True],refined
print('OK · linked refinement with strict rank propagation')
source.write_text(source.read_text()+'# new revision\n')
assert '*' in test(m,book)['disclosure']['gaps']
print('OK · changed source snapshot')
