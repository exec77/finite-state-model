"""Finite case analysis. Reads JSON and referenced source bytes only."""
import runpy
import argparse, csv, hashlib, json, re, subprocess, shutil, textwrap
from pathlib import Path
from collections import defaultdict, deque

HERE=Path(__file__).resolve().parent
def check(ok,msg):
    if not ok: raise ValueError(msg)
def dump(x): return json.dumps(x,ensure_ascii=False,indent=2)
def walk(starts,adj):
    paths={s:[] for s in starts}
    q=deque(paths)
    while q:
        s=q.popleft()
        for t,k in adj[s]:
            if t not in paths:
                paths[t]=paths[s]+[k]
                q.append(t)
    return paths

def outcomes(region, adj, goals, stops, exclude=()):
    """Keep the original region. Only future transitions change."""
    rev = defaultdict(list)
    degree = {}
    for s in region:
        degree[s] = 0
        for t, key in adj.get(s, ()):
            if key not in exclude:
                rev[t].append(s)
                degree[s] += 1

    def backwards(seed, universal):
        found = set(seed)
        pending = deque(seed)
        left = degree.copy()
        while pending:
            for s in rev[pending.popleft()]:
                left[s] -= 1
                if s not in found and (not universal or left[s] == 0):
                    pending.append(s)
                    found.add(s)
        return found

    return (backwards(goals, False), backwards(goals, True),
            backwards(goals | stops, True))


def ranks(adj, goals, must, cuts=()):
    """Finite worst-case distance to first delivery for the universal set."""
    rank = dict.fromkeys(goals, 0)
    parents = defaultdict(set)
    waiting = {}
    for s in must - goals:
        targets = {t for t, k in adj[s] if k not in cuts}
        check(targets and targets <= must, f'Неверное продолжение {s}')
        waiting[s] = len(targets)
        for t in targets:
            parents[t].add(s)
    longest = defaultdict(int)
    ready = deque(rank)
    while ready:
        t = ready.popleft()
        for s in parents[t]:
            waiting[s] -= 1
            longest[s] = max(longest[s], rank[t])
            if not waiting[s]:
                rank[s] = 1 + longest[s]
                ready.append(s)
    check(rank.keys() == must, 'Цикл в области неизбежности')
    return rank


def suffix_analysis(cuts, region, adj, goals, stops, active, path, paths):
    if cuts == {}:
        return {}, []
    check(isinstance(cuts, dict) and cuts.keys() <= active, 'Неизвестное или вытесненное ребро')
    lines = ['## Условный расчёт после последнего сбоя',
             'Все ранее достижимые состояния сохранены. Ограничены только будущие переходы.']
    for key, info in cuts.items():
        check(isinstance(info, dict) and all(isinstance(info.get(f), str) and info[f].strip()
              for f in ('reason', 'risk')), 'Нужны основание и риск исключения '+key)
        lines.append(f"Исключено {key} — {info['reason']}. Риск — {info['risk']}")
    can, must, complete = outcomes(region, adj, goals, stops, cuts)
    rank = ranks(adj, goals, must, cuts)
    residual = region - must
    blocked = sorted(s for s in residual - stops if not any(k not in cuts for _, k in adj[s]))
    lines.append(f'Из {len(region)} состояний выдача достижима из {len(can)}, неизбежна из {len(must)}. '
                 f'Законный конец неизбежен из {len(complete)}.')
    lines.append(f'Тупики после исключений — {len(blocked)}. Максимальный ранг выдачи — {max(rank.values(), default="не установлено")}.')
    examples = []
    if residual:
        start = min(residual, key=lambda s: (len(paths[s]), s))
        seen = set()
        v = start
        while v not in seen:
            seen.add(v)
            step = next(((t,k) for t,k in adj[v] if t in residual and k not in cuts), None)
            if step is None:
                break
            v, key = step
            examples.append(' —'+key+'→ '+v)
        lines.append('До границы — '+path(start)+' | после — '+start+''.join(examples)+
                     (' · цикл' if step else ' · законная остановка' if v in stops else ' · тупик'))
    changes = {}
    for key in cuts:
        _, restored, _ = outcomes(region, adj, goals, stops, cuts.keys()-{key})
        changes[key] = dict(lost=sorted(must-restored), gained=sorted(restored-must))
        lines.append(f'Возврат {key} — неизбежность из {len(restored)} состояний. '
                     f'Потеряли гарантию {len(must-restored)}, приобрели {len(restored-must)}.')
    classes = defaultdict(set)
    for key, info in cuts.items():
        if 'class' in info:
            check(isinstance(info['class'], str) and info['class'].strip(), 'Пустой класс '+key)
            classes[info['class']].add(key)
    by_class = {}
    for label, keys in classes.items():
        possible, guaranteed, _ = outcomes(region, adj, goals, stops, cuts.keys()-keys)
        by_class[label] = dict(edges=sorted(keys), lost=sorted(must-guaranteed),
                               gained=sorted(guaranteed-must), no_path=sorted(region-possible))
        lines.append(f'Возврат класса {label} · CAN {len(possible)} · MUST {len(guaranteed)}.')
    return dict(no_path=sorted(region-can), restore_classes=by_class,
                can=sorted(can), must=sorted(must), complete=sorted(complete),
                rank=rank, blocked=blocked, restore=changes), lines


def analyze(m,root,source=None,baseline=None,previous=None):
    N=m['states']; E=m['edges']; starts=m['starts']
    check(starts and set(starts)<=N.keys(),'Проверьте входы')
    check(all(re.fullmatch('[a-zA-Z][a-zA-Z0-9_]*',s) for s in [*N,*E]),'ID')
    check(len(set(m['stages']))==len(m['stages']),'Повтор этапа')
    adj=defaultdict(list); rules=defaultdict(list)
    issues=[]; unknown=[]; unsafe=[]; hashes={}
    def evidence(ref):
        name,a,b=ref.rsplit(':',2)
        p=(root/name).resolve()
        check(not Path(name).is_absolute() and root in p.parents and p.is_file(),ref)
        data=p.read_bytes()
        check(1<=int(a)<=int(b)<=len(data.splitlines()),ref)
        hashes[name]=hashlib.sha256(data).hexdigest()
    for k,e in E.items():
        s,t=e['src'],e['dst']
        check(s in N and t in N,'Неверная ссылка '+k)
        check(all(e.get(f) for f in 'event label guard actor action effect proof recovery refs'.split()),k)
        check(type(e['priority']) is int,k)
        for ref in e['refs']: evidence(ref)
        check(e['event'] in N[s]['events'],k+' вне алфавита')
        domain=N[s]['events'][e['event']]
        if e['cases'] is None: unknown.append(k+' — условие не установлено')
        else: check(e['cases'] and set(e['cases'])<=set(domain),k)
        rules[s,e['event']].append(k)
    active=set(); gaps=[]; conflicts=[]
    for s,n in N.items():
        check(n['actions'] and len(n['tip'])==5 and all(n['tip']),s)
        check(set(n['done'])<=set(m['stages']) and len(set(n['done']))==len(n['done']),s)
        if n.get('terminal'):
            check(n['terminal'] in ('goal','stop') and not n['events'],s)
        for ev,domain in n['events'].items():
            check(domain and len(set(domain))==len(domain),s+ev)
            for x in domain:
                tag=f'{s} / {ev} / {x}'
                keys=rules[s,ev]
                certain=[k for k in keys if x in (E[k]['cases'] or [])]
                top=max((E[k]['priority'] for k in certain),default=float('-inf'))
                winners=[k for k in certain if E[k]['priority']==top]
                maybe=[k for k in keys if E[k]['cases'] is None and E[k]['priority']>=top]
                active.update(winners+maybe)
                if not winners and not maybe: gaps.append((s,tag+' — пропуск'))
                if len(winners)>1 and not any(E[k]['priority']>top for k in maybe):
                    conflicts.append((s,tag+' — конфликт '+', '.join(winners)))
    for k,e in E.items():
        if k not in active: continue
        s,t=e['src'],e['dst']
        adj[s].append((t,k))
    paths=walk(starts,adj); R=set(paths)
    inventory = None
    if 'inventory' in m:
        review = runpy.run_path(str(HERE/'inventory.py'))['review']
        inventory = review(m['inventory'], active, evidence)
    preflight = None
    if 'audit_plan' in m or 'required_cases' in m or source is not None:
        for item in m.get('audit_plan', []) + m.get('required_cases', []):
            for ref in item.get('refs', []):
                evidence(ref)
        preflight = runpy.run_path(str(HERE/'preflight.py'))['check_plan'](m, source, root, active, R)
    controls=runpy.run_path(str(HERE/'assurance.py'))
    independent=controls['requirements'](m,baseline,evidence) if baseline is not None else None
    scope_index=controls['snapshot'](m,source,preflight,active,paths)
    versions=controls['visibility'](m,paths,adj)
    declared={s for s in R if N[s].get('terminal')=='goal' or N[s].get('delivered') is True}
    def same_version(s):
        versions = N[s].get('delivery_versions')
        if versions is None:
            return 'delivery_versions' not in N[s] and 'required_parts' not in m
        return (isinstance(versions, dict) and bool(versions)
                and isinstance(N[s].get('version'), str) and bool(N[s]['version'].strip())
                and set(versions) == set(m.get('required_parts', versions))
                and all(v == N[s]['version'] for v in versions.values()))
    unverified = {s for s in declared if N[s].get('access', 'recipient') != 'recipient'}
    goals={s for s in declared-unverified if set(N[s]['done'])==set(m['stages']) and N[s].get('receipt')
           and not N[s]['owed'] and same_version(s)}
    stops={s for s in R if N[s].get('terminal')=='stop' and not N[s]['owed']}
    can, must, closed = outcomes(R, adj, goals, stops)
    rank = ranks(adj, goals, must)
    if independent:
        primary=controls['goals_for'](m,declared,independent)
        pc,pu,_=outcomes(R,adj,primary,stops)
        independent.update(goals=sorted(primary),can=sorted(pc),must=sorted(pu))
        if primary!=goals:
            independent['errors'].append('Точки выдачи по требованиям и модели различаются')
        unknown.extend(independent['errors'])
    pending = {s for s in R if N[s].get('background')}
    finished = {s for s in goals|stops if N[s].get('terminal') and s not in pending}
    _, drained, _ = outcomes(R, adj, finished, set())
    def route(s,keys):
        return s+''.join(' —'+k+'→ '+E[k]['dst'] for k in keys)
    def path(s):
        return route(E[paths[s][0]]['src'] if paths[s] else s,paths[s])
    excluded = m.get('exclude_future', {})
    conditional = {'issues': [], 'unsafe': []}
    def flag(s,msg,bag,edge=None):
        detail = path(s)+' · '+msg
        bag.append(detail)
        if excluded and edge not in excluded and bag is not unknown:
            conditional['issues' if bag is issues else 'unsafe'].append(detail)
    for s in versions['mixed']:
        flag(s,'одновременно показаны разные версии '+str(N[s]['visible_versions']),unsafe)
    unknown.extend(versions['gaps'])
    for s,msg in gaps+conflicts:
        if s in R:flag(s,msg,issues)
    for s in sorted(R):
        n=N[s]
        if not n.get('terminal'):
            if not n['owed'] and s not in pending:flag(s,'нет открытой обязанности',issues)
            if not adj[s]:flag(s,'тупик',issues)
            if not n.get('owner') or not n.get('wake'):flag(s,'нет владельца или пробуждения',issues)
        elif n['owed']:flag(s,'не закрыты обязанности '+str(n['owed']),issues)
        if n.get('terminal') and s in pending:
            flag(s,'фоновая работа не завершена',issues)
        if s in unverified:
            flag(s,'доступ получателя не установлен',unknown)
        if s in declared-goals-unverified:
            flag(s,'не подтверждена полная выдача' if same_version(s) else 'не согласованы версии комплекта',unsafe)
        for name in m['invariants']:
            value=n['checks'].get(name)
            if value is False:flag(s,name+' — нарушение',unsafe)
            elif value is not True:flag(s,name+' — не установлено',unknown)
        for t,k in adj[s]:
            e=E[k]
            lost=set(n['owed'])-set(N[t]['owed'])-set(e.get('settled',[]))
            if lost:flag(s,k+' потеря обязанности '+str(sorted(lost)),issues,k)
            bg_lost = set(n.get('background', [])) - set(N[t].get('background', [])) - set(e.get('background_settled', []))
            if bg_lost:
                flag(s,k+' потеря фоновой обязанности '+str(sorted(bg_lost)),issues,k)
            if s in goals and t not in goals:
                flag(s,k+' утрачено подтверждение выдачи',unsafe,k)
            if 'decision' in e:
                decision = e['decision']
                check(isinstance(decision, dict) and all(
                    isinstance(values, list) and all(isinstance(v, str) and v for v in values)
                    for values in decision.values()), 'Некорректное решение '+k)
                opened, fixed, removed, defects = (set(decision.get(f, [])) for f in
                                                    ('opened','confirmed','withdrawn','repair'))
                conflict = ((opened | defects) & (removed | fixed)) | (removed & fixed)
                expected = (set(n['owed']) - fixed - removed) | opened | defects
                if set(e.get('settled', [])) != fixed | removed:
                    flag(s,k+' закрытие не совпадает с решением',unsafe,k)
                if conflict:
                    flag(s,k+' несовместимые решения '+str(sorted(conflict)),unsafe,k)
                if expected != set(N[t]['owed']):
                    flag(s,k+' неверный остаток, ожидается '+str(sorted(expected)),unsafe,k)
                if 'assigned' in decision:
                    assigned = set(decision['assigned'])
                    if not assigned or not assigned <= expected:
                        flag(s,k+' пустое или неверное назначение',issues,k)
            if e.get('handoff') is False:flag(s,k+' нет подтверждённой передачи',issues,k)
            elif e.get('handoff') is not True:flag(s,k+' передача не установлена',unknown)
            if e.get('safe') is False:flag(s,k+' нарушено ограничение',unsafe,k)
            elif e.get('safe') is not True:flag(s,k+' безопасность не установлена',unknown)
    witness={}; loops={}; regressions=[]
    for s in sorted(R-must):
        v=s; seen={}; tail=[]
        while v not in seen and adj[v]:
            seen[v]=len(tail)
            v,k=next((t,k) for t,k in adj[v] if t not in must)
            tail.append(k)
        why='цикл к '+v if v in seen else ('завершение без выдачи' if v in stops else 'тупик')
        witness[s]=path(s)+' | '+route(s,tail)+' · '+why
        for t,k in adj[s]:
            back=walk([t],adj)
            if s in back:
                loops[k]=route(s,[k]+back[s])
                # Any obligation removed here must be present again on return.
                removed = set(N[s]['owed']) - set(N[t]['owed'])
                if removed:
                    regressions.append(dict(state=s, prefix=paths[s], cycle=[k]+back[s],
                                            reopened=sorted(removed)))
    for s in sorted(pending & must):
        for t,k in adj[s]:
            back=walk([t],adj)
            if s in back:
                loops[k]=route(s,[k]+back[s])
    boundaries = None
    if 'boundaries' in m or preflight is not None:
        review = runpy.run_path(str(HERE/'boundaries.py'))['review']
        boundaries = review(m, paths, active, evidence, preflight)
        if preflight is not None:
            runpy.run_path(str(HERE/'followup.py'))['finish'](preflight, boundaries)
    if independent:
        controls['reconcile'](m,baseline,independent,preflight,boundaries,paths,active,evidence)
        for claim in independent['claims']:
            if claim['status']=='contradiction':
                message='Содержание расходится с фактом · '+str(claim)
                unsafe.append(message)
                if excluded:
                    conditional['unsafe'].append(message)
    uncertain=any(E[k]['cases'] is None and E[k]['src'] in R for k in active) or not m.get('coverage')
    if not m.get('basis'):unknown.append('Обоснование конечности не установлено')
    if not m.get('coverage'):unknown.append('Полнота алфавита не установлена')
    if not m['invariants']:unknown.append('Инварианты не заданы')
    def status(fail,unsure=False):return 'нет' if fail else ('не установлено' if unsure else 'да')
    lines=['# '+m['title']]+['**'+a+'** — '+str(m[b]) for a,b in [
        ('Версия','version'),('Граница и получатель','scope'),('Последнее решение','human'),('Критерий выдачи','goal'),
        ('Конечная абстракция','basis'),('Охват','coverage'),('Допущения и пределы','limits'),
        ('Наблюдения','observations'),('Целевая архитектура','target'),('Расхождения и предложения','delta')]]
    if preflight is not None:
        lines += ['## Охват до расчёта',
                  f"Проверок в плане — {preflight['planned']}. Обработчиков в описи — {preflight['handlers']}.",
                  'Обоснованные по разметке исключения — '+str(preflight['excluded'])]
        lines.extend('Не установлено · '+gap for gap in preflight['gaps'][:20])
        if len(preflight['gaps'])>20:
            lines.append('Показаны первые 20 из '+str(len(preflight['gaps']))+' · все ключи в analysis.json → preflight.gaps')
    elif 'boundaries' in m:
        lines.append('Независимый план проверок не задан. Охват смысловой разметки не установлен.')
    if independent:
        lines+=['## Цель по отдельной описи','Получатель — '+str(independent['recipient'])]
        for k,r in independent['parts'].items():
            lines.append(k+' · '+str(r.get('basis'))+' · '+str(r.get('refs')))
        lines.append(f'На тех же рёбрах по внешней цели · CAN {len(pc)} · MUST {len(pu)}.')
        for s in starts:
            lines.append(s+' · CAN '+status(s not in pc)+' · MUST '+status(s not in pu))
    lines+=['## Проверка конечного графа',
       'Граф конечен. Достаточность абстракции требует сверки с реализацией.',
       'Инварианты — '+', '.join(m['invariants']),
       f'Достижимы {len(R)} из {len(N)}. Вне обхода — '+(', '.join(sorted(N.keys()-R)) or 'нет'),
       'Полнота по объявленным случаям — '+status(any(s in R for s,_ in gaps),uncertain),
       'Однозначность выбора — '+status(any(s in R for s,_ in conflicts),bool(uncertain or any(s in R for s,_ in gaps))),
       'Замкнутость с передачами — '+status(issues,bool(unknown)),
       'Безопасность по заданным проверкам — '+status(unsafe,bool(unknown)),
       f'Выдача достижима из {len(can)} состояний, неизбежна из {len(must)}. Законный конец с выдачей или без неё неизбежен из {len(closed)}.',
       'Здесь учитываются только рёбра модели. Неизвестные условия включены как возможные, пропуски не дополнены. При пробелах, конфликтах или неизвестных фактах гарантия для реализации не установлена. Справедливость планирования не предполагается.']
    for s in starts:
        if issues or unknown or unsafe:
            lines.append('**Гарантия выдачи для '+s+' не установлена.** Следующие числа и ответы относятся только к нанесённым рёбрам.')
        lines.append(f'Вход **{s}** · выдача достижима — {status(s not in can)}, неизбежна — {status(s not in must)}, законный конец неизбежен — {status(s not in closed)}.')
    for title,items in [('Пробелы',issues),('Нарушения',unsafe),('Не установлено',unknown),
        ('Примеры выдачи',[path(s) for s in sorted(goals)]),('Без пути к выдаче',sorted(R-can)),
        ('Контрпримеры по состояниям',witness.values()),('Возвраты по рёбрам',loops.values()),
        ('Вытесненные правила',sorted(E.keys()-active)),('Основания выхода и ожидания',[m['progress']])]:
        lines+=['## '+title,'\n'.join('- '+i for i in items) or 'Нет.']
    if regressions:
        lines += ['## Возвращение обязательств в графе',
                  'Проверьте допустимость ответов, возврат того же ID и основание прогресса по коду.']
        for item in regressions:
            lines.append(path(item['state'])+' · '+route(item['state'],item['cycle'])+
                         ' · возвращены '+str(item['reopened']))
    suffix, extra = suffix_analysis(m.get('exclude_future', {}), R, adj, goals, stops, active, path, paths)
    lines += extra
    def verdict(failed, uncertain=False):
        if uncertain:
            return 'не установлено'
        return 'опровергнуто контрпримером' if failed else 'доказано в заявленных границах'
    combinations = [s for s in R if N[s].get('components')]
    incomplete = bool(unknown or any(s in R for s,_ in gaps+conflicts))
    lines += ['## Заключение по графу',
              'Этапы пользователя — '+', '.join(m['stages']),
              'Действия — '+', '.join(sorted({a for s in R for a in N[s]['actions']})),
              f'Достижимые технические состояния — {len(R)}. Из них с явным составом связанных автоматов — {len(combinations)}.',
              'Безопасность — '+verdict(unsafe, bool(unknown) and not unsafe),
              'Замкнутость переходов — '+verdict(issues, bool(unknown) and not issues)]
    for s in starts:
        lines += [f'{s} · достижимость выдачи — '+verdict(s not in can, incomplete),
                  f'{s} · неизбежность выдачи — '+verdict(s not in must, incomplete)]
    if extra:
        lines.append('Для условной проверки см. раздел после последнего сбоя. Итоги выше относятся к строгому графу.')
    lines.append('Максимальный ранг выдачи — '+str(max(rank.values(), default='не установлено')))
    if pending:
        lines += ['## Завершение фоновых обязанностей',
                  f'Независимо от выдачи полное завершение с законным концом неизбежно из {len(drained)} / {len(R)}.',
                  'Вне гарантии — '+(', '.join(sorted(R-drained)) or 'нет')]
    if inventory is not None:
        lines += ['## Независимая опись · '+str(m['version']),
                  f"Точек — {inventory['points']}, с пробелами трассы — {len(inventory['gaps'])}.",
                  'Классы — '+str(inventory['categories']),
                  'Точки с неизвестной оценкой — '+str(sum(r.get('category','unknown')=='unknown' for r in m['inventory']))+
                  '. Синтаксическая опись не подтверждает применение результата.',
                  'Без связи с графом — '+str(inventory['unmapped']),
                  'Рёбра без обратной связи — '+str(inventory['unlinked']),
                  'Неполные описания — '+str(inventory['incomplete'])]
        for row in m['inventory']:
            missing = sorted(set(row['outcomes'])-set(row['seen']))
            if missing or row.get('category') == 'mismatch':
                lines.append(' · '.join(str(row.get(f) or 'не установлено') for f in
                    ('ref','symbol','point','condition'))+' · вне трассы '+str(missing)+' · '+
                    ' · '.join(str(row.get(f) or 'не установлено') for f in
                    ('category','applies','basis','effect','next')))
    mismatch = inventory and inventory['mismatch']
    if suffix:
        cuts=set(m['exclude_future'])
        protected={k for k in cuts if E[k].get('role') in ('recovery','legal','regression')}
        last={s:sorted(k for _,k in adj[s]) for s in sorted(R) if adj[s] and all(k in cuts for _,k in adj[s])}
        suffix.update(last_exit=last,lost_can=sorted(can-set(suffix['can'])),protected=sorted(protected),
                      unclassified=sorted(k for k in cuts-protected if E[k].get('role')!='failure'))
        for s,keys in last.items():
            lines.append('Удалён последний выход · '+path(s)+' · '+str(keys))
        lines.append('Утрата пути · '+str(suffix['lost_can'])+' · требуют проверки исключения '+
                     str(suffix['protected']+suffix['unclassified']))
        if independent:
            for label,removed in [('filtered',cuts),('restored',cuts-protected)]:
                c,u,_=outcomes(R,adj,primary,stops,removed)
                independent[label]=dict(can=sorted(c),must=sorted(u))
                lines.append(('После исключений' if label=='filtered' else 'С возвратом законных исходов и восстановлений')+
                             f' по внешней цели · CAN {len(c)} · MUST {len(u)}.')
        for state in suffix['blocked']:
            if adj[state]:
                conditional['issues'].append(path(state)+' · тупик после исключений')
        suffix.update(conditional)
        lines.append('После исключений · пробелы — '+str(len(suffix['issues']))+
                     ', нарушения — '+str(len(suffix['unsafe'])))
        _, drained_after, _ = outcomes(R, adj, finished, set(), m['exclude_future'])
        suffix['drained'] = sorted(drained_after)
        lines.append(f'После исключений полное завершение неизбежно из {len(drained_after)} / {len(R)}.')
    lines.append('Соответствие реализации — '+('опровергнуто по внесённому контрпримеру.' if mismatch else
                 'не установлено автоматическим расчётом. Нужна независимая сверка ветвей и принятия.'))
    refinement = None
    if 'refinement' in m:
        check_tree = runpy.run_path(str(HERE/'refinement.py'))['audit']
        refinement, details = check_tree(m, adj, paths, stops, dict(can=can, must=must, rank=rank),
                                    suffix, inventory, bool(issues or unsafe or unknown))
        lines += details
    if boundaries is not None:
        if preflight is not None:
            titles = dict(unreviewed='Вне плана',incomplete='Не хватает данных',open='Открытый вопрос',
                          excluded='Исключено по основанию',blocked='Обнаружен разрыв',
                          traced='Действие прослежено',unknown='Не установлено')
            summary = ', '.join(titles[k]+' — '+str(v) for k,v in preflight['summary'].items())
            lines += ['## Проверка продолжения работы', summary or 'Нет цепочек для сверки.',
                      'Совпадения имён полей требуют сверки с кодом. См. followup.json.']
            if preflight['limits']:
                lines.append('Продолжение не подтверждено для '+str(len(preflight['limits']))+
                             ' случаев. Все основания в followup.json → limits.')
                for limit in preflight['limits'][:8]:
                    lines.append(' · '.join(filter(None,limit['key']))+' — '+' / '.join(limit['reasons']))
            for row in boundaries['continuations']:
                s = row['state']
                calc = suffix or dict(can=can, must=must, drained=drained)
                row['progress'] = dict(can=s in calc['can'], must=s in calc['must'],
                                       drained=s in calc['drained'], conditional=bool(suffix))
                lines.append(row['case']+' · '+titles[row['status']]+' · '+row['detail']+
                             (' · после исключений' if suffix else ' · строгий граф')+
                             ' · путь / неизбежность / завершение — '+
                             ' / '.join('да' if row['progress'][f] else 'нет' for f in ('can','must','drained')))
        lines += ['## Смысловая сверка по разметке агента',
                  'Проверено записей — '+str(len(boundaries['checks']))+
                  '. Обоснования и полноту фильтров сверяет аналитик. Расчёт графа выше выполнен независимо.']
        for row in boundaries['checks']:
            if 'detail' in row:
                detail = row['detail']
            elif 'matched' in row:
                detail = row['state']+' · '+row['status']+' · отобрали '+str(row['matched'])
            elif 'sources' in row:
                detail = ('источники '+str(row['sources'])+' · сняты '+str(row['withdrawn'])+
                          ' · ожидались '+str(row['expected'])+' · переданы '+str(row['assigned']))
            else:
                detail = (' → '.join(row['states'])+' · открыты повторно '+str(row['reopened'])+
                          ' · мера убывает на пути — '+('да' if row['decreasing'] else 'не установлено'))
            lines.append(row['case']+' · '+detail)
        for key, title in [('findings','Расхождение'), ('unknown','Не установлено')]:
            for row in boundaries[key]:
                where = path(row['state']) if row['state'] in paths else 'нет пути в разметке'
                lines.append(' · '.join([title, row['case'], where, row['reason']]))
    v=m.get('demoStart',starts[0]); check(v in starts,'demoStart')
    trace=m['demo']; frames=[v]
    for k in trace:
        check(k in active and E[k]['src']==v,'Разрыв Play '+k)
        v=E[k]['dst'];frames.append(v)
    check(v in goals|stops or not adj[v] or v in frames[:-1],'Незавершённый Play')
    note=('Выдача по модели' if v in goals else 'Выдача не подтверждена' if v in declared else 'Без выдачи' if v in stops else 'Цикл' if adj[v] else 'Тупик')
    check(all(isinstance(a,str) and a.strip() for n in N.values() for a in n['actions']),'Пустое действие')
    boundary_warning = boundaries and (boundaries['findings'] or boundaries['unknown'])
    result=dict(model=m,preflight=preflight,regressions=regressions,boundaries=boundaries,refinement=refinement,no_path=sorted(R-can),inventory=inventory,rank=rank,drained=sorted(drained),suffix=suffix,frames=frames,note=note,warning=bool(boundary_warning or issues or unknown or unsafe or mismatch or (refinement and refinement["gaps"])),
        active=sorted(active),reachable=sorted(R),can=sorted(can),must=sorted(must),complete=sorted(closed),
        issues=issues,unknown=unknown,unsafe=unsafe,witness=witness,loops=loops,sha256=hashes,scope_index=scope_index,visibility=versions)
    if independent:
        result['baseline']=independent
    if previous is not None:
        result['losses']=controls['compare_scope'](previous,result)
    controls['conclude'](result,lines)
    result['audit_status']='graph_only'
    result['convergence']=runpy.run_path(str(HERE/'convergence.py'))['progress'](result)
    for mode,row in result['convergence'].items():
        lines.append(f"Граф · {mode} · состояний с долгом {len(row['obligations'])} · вне MUST {len(row['outstanding'])}")
        if row.get('example'):
            lines.append('Контрпример в графе · '+str(row['example']))
    return result, '\n\n'.join(lines)

def svg(data,mobile=False):
    m=data['model']; N=m['states']; E=m['edges']
    def q(x):
        return json.dumps('\n'.join(textwrap.wrap(x,22)),ensure_ascii=False)
    lines=['digraph { graph [pad=.42 nodesep=.44 ranksep=.57 bgcolor="white" outputorder=edgesfirst rankdir='+('TB' if mobile or m.get('vertical') else 'LR')+'];',
        'node [fontname="Arial" fontsize=14 color="#95a3b3" fontcolor="#213343" penwidth=1.35 style="rounded,filled" fillcolor="#f8fafc" shape=box margin=".18,.13"];',
        'edge [fontname="Arial" fontsize=12 fontcolor="#47596a" color="#8797a6" arrowsize=.75 penwidth=1.45];']
    def node(i,s,title,extra=''):
        lines.append(f'{i} [id="{i}" class="s_{s}" label={q(title)} {extra}];')
    for s,n in N.items():
        a=n['actions']
        entry='in'+s; end='out'+s
        diamond='shape=diamond width=.44 height=.44 fixedsize=true margin=0 style=filled'
        if len(a)>1:
            node(entry,s,'+',diamond);node(end,s,'+',diamond)
            for j,title in enumerate(a):
                i=f'a{s}_{j}'
                node(i,s,title)
                lines.append(f'{entry}->{i}->{end} [class="s_{s}"];')
        else:
            node(entry,s,a[0],'shape=oval' if n.get('terminal') else '')
            end=entry
        if sum(E[k]['src']==s for k in data['active'])>1:
            node('x'+s,s,'×',diamond)
            lines.append(f'{end}->x{s} [class="s_{s}"];')
            end='x'+s
        for k in data['active']:
            e=E[k]
            if e['src']==s:
                lines.append(f'{end}->in{e["dst"]} [id="e_{k}" label={q(e["label"])}];')
    lines.append('}')
    cmd=['dot','-Tsvg'] if shutil.which('dot') else ['node',str(HERE/'viz.cjs')]
    raw=subprocess.run(cmd,input='\n'.join(lines),text=True,capture_output=True)
    check(raw.returncode==0,raw.stderr)
    return re.sub(r'<!--.*?-->|<title>.*?</title>','',raw.stdout[raw.stdout.index('<svg'):],flags=re.S)

def unique(pairs):
    out={}
    for k,v in pairs:
        check(k not in out,'Повтор ключа '+k)
        out[k]=v
    return out

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for arg in ('model','root','out'):parser.add_argument(arg,type=Path)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--controls',type=Path)
    mode.add_argument('--graph-only',action='store_true')
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--previous',type=Path)
    parser.add_argument('--scan',action='append',help='Independent scope JSON or prefix=scope.json')
    opt=parser.parse_args()
    source=runpy.run_path(str(HERE/'followup.py'))['load_scans'](opt.scan)
    models=json.loads(opt.model.read_text(encoding='utf8'),object_pairs_hook=unique)
    check(isinstance(models,list) and models,'Ожидается список режимов')
    check(len({m['title'] for m in models})==len(models),'Повтор режима')
    intents=[m.get('intent',m['title']) for m in models]
    check(len(set(intents))==len(intents),'Повтор намерения')
    spec={}
    if opt.baseline:
        spec=json.loads(opt.baseline.read_text(encoding='utf8'),object_pairs_hook=unique)
        check(set(spec)==set(intents) and all(isinstance(v,dict) for v in spec.values()),'Нужна опись каждого намерения')
    prior={}
    if opt.previous:
        for old in json.loads(opt.previous.read_text(encoding='utf8'),object_pairs_hook=unique):
            key=old['model'].get('intent',old['model']['title'])
            check(key not in prior,'Повтор намерения в предыдущей проверке')
            prior[key]=old
    result=[];reports=[];svgs=[]
    for m in models:
        key=m.get('intent',m['title'])
        d,r=analyze(m,opt.root.resolve(),source,spec.get(key),prior.get(key))
        result.append(d);reports.append(r);svgs.append([svg(d),svg(d,True)])
    if opt.previous:
        lost=runpy.run_path(str(HERE/'assurance.py'))['compare_runs'](prior.values(),result)
        removed=sorted(prior.keys()-set(intents))
        for i,d in enumerate(result):
            key=intents[i]
            if removed or key not in prior or lost:
                d['warning']=True
                d['coverage_status']='не установлено'
                d.setdefault('losses',{}).update(removed_intents=removed,no_previous=key not in prior,run=lost)
                reports[i]=reports[i].replace('Охват · представленные проверки пройдены','Охват · не установлено')
                reports[i]='**Не установлено · требуется сверка проходов** · исчезнувшие намерения '+str(removed)+', потери по категориям '+str({k:len(v) for k,v in lost.items()})+' · см. analysis.json → losses.\n\n'+reports[i]
    audit=runpy.run_path(str(HERE/'convergence.py'))
    packet,errors=audit['load'](opt.controls,opt.root.resolve(),intents,[opt.model,opt.baseline,opt.previous])
    for i,d in enumerate(result):
        summary=audit['finish'](d,packet,errors,opt.graph_only,opt.root.resolve())
        if d['audit_status']!='checked_scope':
            reports[i]=reports[i].replace('Охват · представленные проверки пройдены','Охват · не установлено')
        if packet and not d.get('baseline'):
            reports[i]=reports[i].replace('Независимая опись не задана','См. отдельную опись --controls. Расширенный --baseline не задан.')
            if d['audit_status']=='checked_scope':
                reports[i]=reports[i].replace('Охват · не установлено','Охват · сверены заявленные границы')
        reports[i]=summary+'\n\n'+reports[i]
        print(d['audit_status'],d['independent_controls']['findings'][:3])
    out=opt.out;out.mkdir(parents=True,exist_ok=False)
    def write(name,x):(out/name).write_text(x,encoding='utf8')
    if any(d['preflight'] for d in result):
        work=[]
        for d in result:
            if d['preflight']:
                plan=d['preflight']
                work.append(dict(title=d['model']['title'], baseline=d.get('baseline'), losses=d.get('losses'), summary=plan['summary'], variants=plan['variants'], limits=plan['limits'], gaps=plan['gaps'],
                                 followup=plan.pop('followup'), readers=plan.pop('readers'),
                                 continuations=d['boundaries']['continuations']))
        write('followup.json',dump(work))
    write('model.json',dump(models));write('analysis.json',dump(result))
    write('report.md','\n\n---\n\n'.join(reports))
    for j,x in enumerate(svgs):write(f'map-{j+1}.svg',x[0])
    with (out/'transitions.tsv').open('w',encoding='utf8',newline='') as f:
        cols='src event cases guard priority label actor action effect proof dst recovery handoff settled safe refs'.split()
        w=csv.writer(f,delimiter='\t');w.writerow(['mode','id','active']+cols)
        def cell(x):
            z=json.dumps(x,ensure_ascii=False) if isinstance(x,list) else str(x)
            return "'"+z if z.lstrip().startswith(('=','+','-','@')) else z
        for d in result:
            for k,e in d['model']['edges'].items():
                w.writerow([cell(d['model']['title']),k,k in d['active']]+[cell(e.get(c,'')) for c in cols])
    template=(HERE.parent/'assets/view.html').read_text(encoding='utf8')
    write('index.html',template.replace('/*DATA*/',dump([result,svgs]).replace('<',r'\u003c')))
    for d in result:
        totals = {k:len(d[k]) for k in ('reachable','can','must','issues','unsafe','unknown')}
        if d['boundaries']:
            totals.update({'boundary_'+k:len(v) for k,v in d['boundaries'].items()})
        if d['preflight']:
            totals['plan_gaps'] = len(d['preflight']['gaps'])
        print(d['model']['title'],totals)

    if any(d['audit_status']=='incomplete' for d in result):
        raise SystemExit(2)
