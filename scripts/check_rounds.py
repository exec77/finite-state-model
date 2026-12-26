"""VIIIA. Paired, offline tests. No imports from a reviewed project."""
import json
import runpy
import tempfile
import subprocess
import sys
from pathlib import Path
from copy import deepcopy
from collections import defaultdict

here=Path(__file__).resolve().parent
engine=runpy.run_path(str(here/'build.py'))
review=runpy.run_path(str(here/'rounds.py'))
assets=here.parent/'assets'


def solve(edges, cuts=()):
    adj=defaultdict(list)
    for key,(a,b) in edges.items():
        adj[a].append((b,key))
    universe=set(engine['walk'](['queued'],adj))
    goals={'received'} & universe
    can,must,_=engine['outcomes'](universe,adj,goals,set(),cuts)
    return can,must,engine['ranks'](adj,goals,must,cuts)


# Grading a batch depends on the number of unchecked items remaining.
def inspect_batch(pending):
    return pending[1:] if pending else pending


loop={'inspect':('queued','check'),'again':('check','check')}
assert solve(loop)[:2]==(set(),set())
optional=dict(loop,finish=('check','received'))
assert 'queued' in solve(optional)[0]-solve(optional)[1]
print('OK terminal loop vs optional exit')
batch=('red','blue','green')
decreasing={'load':('queued',str(len(batch)))}
while batch:
    before=batch
    batch=inspect_batch(batch)
    assert len(batch)<len(before)
    decreasing[str(len(before))]=(str(len(before)),str(len(batch)) if batch else 'received')
assert solve(decreasing)[2]['queued']==len(decreasing)
print('OK decreasing work measure')
# A stalled tram can depart only if a saved request is picked up.
tram={'direct':('queued','received'),'outage':('queued','held')}
assert 'held' not in solve(tram,{'outage'})[0]
assert 'held' in solve(dict(tram,wake=('held','received')),{'outage'})[1]
print('OK pre-recovery domain retained')
goal=dict(recipient='reader',parts=dict.fromkeys(('cover','text','notes','index')))
yes=dict(recipient='reader',access='recipient',receipt='accepted',version='new',owed=[],
         delivery_versions=dict.fromkeys(goal['parts'],'new'))
no=deepcopy(yes)
no['delivery_versions']['index']='old'
assert review['accepted'](yes,goal) and not review['accepted'](no,goal)
print('OK mixed edition rejected')
initial=dict(owed=['tune','hear'],facts=[],information='flat',available=['adjust'],exit_when='in tune')
for update,kind in [(dict(attempt=9,bytes='other'),'repeat'),(dict(owed=['hear'],facts=['tuned']),'partial'),
                    (dict(available=['replace']),'changed'),(dict(owed=['tune','hear','repair']),'regression')]:
    assert review['feedback'](initial,dict(initial,**update))==kind
print('OK repeated, partial, changed and regressed obligations')

base=json.loads((assets/'example.json').read_text())[0]
def branch(m,key,src,dst):
    m['states'][src]['events'][key]=['yes']
    m['edges'][key]=dict(m['edges']['open'],src=src,dst=dst,event=key,label=key,cases=['yes'],
                          guard=key,action=key,effect=dst,role='legal')


def evaluate(m,parent=None):
    d=engine['analyze'](m,assets)[0]
    d['review']=review['review'](d,None,parent,engine,assets)
    return d


m=deepcopy(base)
branch(m,'stay','start','start')
before=evaluate(m)
branch(m,'againHere','start','start')
after=evaluate(m,before)
assert before['must']==after['must'] and before['can']==after['can']
assert 'start' in after['review']['changes']['strict']
m['exclude_future']={'againHere':dict(reason='test',risk='lost lawful exit')}
probe=evaluate(m)['review']['restore']['againHere']
assert probe['parallel'] and probe['cycle'] and not probe['lost']
print('OK extra cycle with identical totals and identical successors')
del m['edges']['stay'],m['states']['start']['events']['stay']
r=evaluate(m)['review']
assert 'start' in r['restore']['againHere']['lost'] and r['next']
assert r['modes']['strict']['example']['success']
print('OK restored lawful loop removes guarantee')
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp)
    def run(*args):
        subprocess.run([sys.executable,'-I',*args],check=True,stdout=subprocess.DEVNULL)
    run(here/'rounds.py','Example',t/'seed.svg')
    assert 'stroke-dasharray' in (t/'seed.svg').read_text()
    run(here/'build.py',assets/'example.json',assets,t/'base')
    (t/'next-model.json').write_text(json.dumps([m]))
    run(here/'build.py',t/'next-model.json',assets,t/'child','--parent',t/'base/analysis.json')
    assert json.loads((t/'child/next.json').read_text())[base['title']]
    assert json.loads((t/'child/analysis.json').read_text())[0]['review']['changes']['strict']
print('OK hypothesis, CLI and next round')

with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp)
    run(here/'check_joint.py','--examples',t/'input')
    spec=json.loads((t/'input/basis.json').read_text())
    spec['edition']['round']=json.loads((assets/'round.json').read_text())
    def joint(name):
        (t/'baseline.json').write_text(json.dumps(spec))
        run(here/'build.py',t/'input/good.json',assets,t/name,'--baseline',t/'baseline.json',
            '--scan',t/'input/scope.json')
        return json.loads((t/name/'analysis.json').read_text())[0]
    a=joint('first')
    assert a['refinement'] and a['baseline']['mechanisms']['resume']['status']=='traced'
    def open_at(d):
        return {r['at'] for r in d['review']['next']}
    assert 'give' in open_at(a) and 'assign' not in open_at(a)
    del spec['edition']['round']['outcomes']['assign']
    b=joint('second')
    assert 'assign' in open_at(b) and a['must']==b['must']
    print('OK missing receiver evidence vs established assignment')
