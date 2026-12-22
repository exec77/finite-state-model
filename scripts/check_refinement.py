"""Offline teaching models. Added branches are hypotheses, never source evidence."""
import json
import runpy
from copy import deepcopy
from pathlib import Path

here = Path(__file__).resolve().parent
assets = here.parent/'assets'
analyze = runpy.run_path(str(here/'build.py'))['analyze']
compare = runpy.run_path(str(here/'compare.py'))['compare']
base = json.loads((assets/'example.json').read_text())[0]
base['refinement'] = json.loads((assets/'refinement.json').read_text())


def run(model):
    return analyze(model, assets)[0]


def branch(m, key, src, dst, failure=False):
    m['states'][src]['events'][key] = ['yes']
    m['edges'][key] = dict(m['edges']['open'], src=src, dst=dst, event=key,
                           cases=['yes'], label=key, action=key, effect=dst,
                           guard=key, proof='Учебная мутация')
    if failure:
        m.setdefault('exclude_future', {})[key] = {
            'class':'temporary', 'reason':'Временная причина исчезла', 'risk':'Возможен новый отказ'}


def check():
    control = run(base)
    tree = control['refinement']
    assert all(g['consistent'] for k,g in tree['groups'].items() if k != 'Альбом')
    assert tree['groups']['Альбом']['strict']['entry_rank']['start'] == 6
    assert tree['gaps'] and control['must'] == control['reachable']
    complete = deepcopy(base)
    del complete['refinement']['remaining']
    assert run(complete)['refinement']['groups']['Альбом']['strict']['certified'] == control['must']
    assert not tree['groups']['Альбом']['strict']['certified']
    branch(complete, 'regress', 'again', 'check', True)
    complete['refinement']['children'][1]['children'][2]['outcomes']['regress'] = ['check','check']
    proof = run(complete)['refinement']['groups']['Альбом']
    assert 'start' not in proof['strict']['certified']
    assert 'start' in proof['conditional']['certified']
    print('OK внутренний цикл с выходом и условная гарантия')
    for state, recovery in [('flagBeforeSend','dispatch'), ('lostReceipt','reconcile'),
                            ('unfinished','resume'), ('stale','freshRequest')]:
        m = deepcopy(base)
        m['states'][state] = dict(m['states']['start'], events={}, wake='')
        branch(m, 'interrupt', 'start', state, state != 'unfinished')
        if state == 'stale':
            branch(m, 'reread', state, state)
            branch(m, 'reject', state, state, True)
        broken = run(m)
        mode = 'conditional' if broken['suffix'] else 'strict'
        result = broken['suffix'] or broken
        assert state in result['no_path'] and state not in result['must']
        witness = broken['refinement']['counterexamples'][mode]
        assert witness['prefix'] == ['interrupt'] and witness['state'] == state
        assert witness['cycle'] == (['reread'] if state == 'stale' else [])
        assert state in compare(control, broken)['new_without_path']
        assert not broken['refinement']['groups']['Альбом']['consistent']
        m['states'][state]['wake'] = 'независимый обход'
        if state == 'stale':
            del m['states'][state]['events']['reread'], m['edges']['reread']
        branch(m, recovery, state, 'end' if state == 'lostReceipt' else 'check')
        if state == 'lostReceipt':
            m['edges'][recovery]['settled'] = ['album']
        fixed = run(m)
        assert (fixed['suffix'] or fixed)['must'] == fixed['reachable']
        delta = compare(broken, fixed)
        assert not delta['new_without_path']
        assert state in fixed['can'] and state not in broken['can']
        assert not fixed['issues'] and not fixed['unsafe']
        assert not fixed['refinement']['groups']['Альбом']['consistent']  # tree still outdated
        print('OK', state, '→', recovery, mode)
    m = deepcopy(base)
    for s in ('left','right'):
        m['states'][s] = dict(m['states']['start'], events={})
        branch(m, 'choose'+s, 'start', s)
        branch(m, 'exit'+s, s, 'check')
    branch(m, 'A', 'left', 'right', True)
    branch(m, 'B', 'right', 'left', True)
    d = run(m)
    assert 'start' in d['can'] and 'start' not in d['must']
    assert all(not x['lost'] for x in d['suffix']['restore'].values())
    assert 'start' in d['suffix']['restore_classes']['temporary']['lost']
    del m['exclude_future']
    assert 'start' not in run(m)['must']
    print('OK A/B · цикл с выходом, возврат класса и законная регрессия')
    m = deepcopy(base)
    m['edges']['give']['decision'] = dict(withdrawn=['album'],repair=['album'])
    assert any('несовместимые' in x for x in run(m)['unsafe'])
    m = deepcopy(base)
    m['required_parts'] = ['a','b']
    m['states']['end'].update(version='v2', delivery_versions={'a':'v2','b':'v1'})
    assert run(m)['no_path'] == control['reachable']
    m['states']['end']['delivery_versions']['b'] = 'v2'
    assert run(m)['must'] == control['must']
    print('OK конфликт групп и совместная версия')
    for field in ('entries','exits'):
        m = deepcopy(base)
        m['refinement']['children'][1][field] = []
        assert not run(m)['refinement']['groups']['Нормализация']['consistent']
    m = deepcopy(base)
    m['edges']['bad']['effect'] = 'другой факт'
    assert not run(m)['refinement']['groups']['Нормализация']['consistent']
    print('OK границы и эффект дочернего действия')


if __name__ == '__main__':
    check()
