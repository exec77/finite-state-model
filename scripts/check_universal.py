"""Public synthetic controls. No project code."""
from copy import deepcopy
from pathlib import Path
import runpy

here=Path(__file__).parent
A=runpy.run_path(str(here/'audit.py'))
K=runpy.run_path(str(here/'kernel.py'))


def fixture(pairs):
    c=dict(starts=['a'],claims={'heat':dict(source='Thermostat test',active=['=','ok',False],
        goal=['=','ok',True],yes=dict(ok=True),near=dict(ok=False),keep=['=','ok',True])})
    states={s:dict(facts=dict(ok=s=='g'),actual=[] if s=='g' else ['heat']) for s in set(''.join(pairs))}
    edges={'e'+str(j):dict(src=s,dst=t,effect=s+t) for j,(s,t) in enumerate(pairs)}
    i=dict(source='test',starts=['a'],states={s:dict(n,ref='probe',closed=True) for s,n in states.items()},
           branches={k:dict(e,ref='probe',atomic='one event',finite='one step') for k,e in edges.items()})
    return c,dict(states=states,edges=edges),i


def solve(args):
    p=A['generate'](*args)
    assert K['check'](*args,p)
    return p


def bad(args,p):
    try:
        K['check'](*args,p)
    except ValueError:
        return
    raise AssertionError('invalid certificate accepted')


for pairs,expected in [(['ag'],(1,1,1)),(['ag','aa'],(1,0,1)),(['ag','ad'],(0,0,1)),
                       (['ag','ab','ba'],(1,0,1)),(['ab','bg'],(1,1,1)),(['ag','ga'],(1,1,0))]:
    args=fixture(pairs)
    p=solve(args)['proofs']['heat']['strict']
    actual=tuple(p['cases'].keys()<=p[k].keys() for k in ('can','must'))+(not p['violations'],)
    assert actual==expected
    print('OK',pairs,actual)
args=fixture(['ag','ad'])
args[2]['states']['d']['closed']=False
assert solve(args)['review']
print('OK unresolved continuation')
args=fixture(['ag','aa'])
for key in ('goal','rank','outcome','trace','assumption','coverage'):
    c,m,i=deepcopy(args)
    p=solve((c,m,i))
    d=p['proofs']['heat']['strict']
    if key=='goal': c['claims']['heat']['goal']=True
    if key=='rank': d['must']['a']=1
    if key=='outcome': del m['edges']['e1']
    if key=='trace': d['cases']['a']['failure']=['e0','e1']
    if key=='assumption': c['exclude']={'e1':{}}
    if key=='coverage': p['review']=[['false','claim']]
    bad((c,m,i),p)
    print('OK rejected',key)
for expr,answer in [(['all',['=','p',True],['=','q',True]],False),(['=','p',True],True)]:
    assert K['holds'](expr,dict(p=True,q=False))==answer
print('OK optional facts')
c,m,i=fixture(['ag','aa'])
m['edges']['e1']['external_failure']=i['branches']['e1']['external_failure']=True
c['exclude']={'e1':dict(source='sensor',scope='future',reason='restored',violation='loss')}
assert 'a' in solve((c,m,i))['proofs']['heat']['conditional']['must']
m['states']['a']['actual']=['other']
assert any(isinstance(x[1],dict) and x[1]['lost'] and x[1]['extra'] for x in solve((c,m,i))['review'])
print('OK both debt differences')
c,m,i=fixture(['ag','aa'])
c['claims']['cool']=dict(source='Second sensor',active=['=','ok',True],goal=['=','ok',False],
                         yes={'ok':False},near={'ok':True})
p=solve((c,m,i))
assert 'g' not in p['proofs']['cool']['strict']['can']
m['edges']['renamed']=m['edges'].pop('e0')
i['branches']['renamed']=i['branches'].pop('e0')
assert solve((c,m,i))['proofs']['heat']['strict']['must']==p['proofs']['heat']['strict']['must']
print('OK joint obligations and renaming')
