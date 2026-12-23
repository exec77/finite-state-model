"""Cross-check a separate, analyst-supplied inventory. No target code execution."""
import json


def same(a,b):
    return json.dumps(a,sort_keys=True)==json.dumps(b,sort_keys=True)


def endpoint(model, spec, evidence):
    errors = []
    parts = spec.get('parts',{})
    if not isinstance(parts,dict):
        raise ValueError('Ожидается словарь обязательных результатов')
    if not parts or not spec.get('recipient'):
        errors.append('нет состава цели или получателя')
    for part, requirement in parts.items():
        if not requirement.get('basis') or not requirement.get('refs'):
            errors.append(part+' · нет основания в первичных требованиях')
        for ref in requirement.get('refs',[]):
            evidence(ref)
    selected = model.get('required_parts',[])
    extra, lost = sorted(set(selected)-set(parts)), sorted(set(parts)-set(selected))
    if extra or lost or len(selected)!=len(set(selected)):
        errors.append('расхождение состава цели · сверх требований '+str(extra)+' · пропущено '+str(lost))
    return dict(parts=parts, recipient=spec.get('recipient'), errors=errors,
                extra=extra, missing=lost, mechanisms={})


def inspect(spec, result, plan, boundaries, evidence, edges):
    traces = (boundaries or {}).get('continuations',[])
    variants = (plan or {}).get('variants',[])
    for ident, expected in spec.get('mechanisms',{}).items():
        errors = []
        key = expected.get('key')
        if not expected.get('refs') or not expected.get('basis'):
            errors.append('нет независимого основания')
        for ref in expected.get('refs',[]):
            evidence(ref)
        window = expected.get('window','entry')
        matches = [t for t in traces if t['key']==key and t['window']==window]
        samples = [v for v in variants if v['key']==key and v['status']=='matched']
        item = result['mechanisms'][ident] = dict(key=key, window=window, errors=errors,
            status='unverified', refs=expected.get('refs',[]), evidence=expected)
        if len(samples)!=1:
            errors.append('вход не сверён с описью вариантов')
        if len(matches)!=1:
            errors.append('нет однозначного пути до проверки продолжения')
            continue
        t = matches[0]
        item.update(prefix=t['prefix'],state=t['state'],owner=t['owner'],wake=t['wake'])
        if not t['owner'] or not t['wake'] or t.get('independent_wake') is not True or not expected.get('wake_refs'):
            errors.append('не подтверждён запуск без прежнего инициатора')
        for ref in expected.get('wake_refs',[]):
            evidence(ref)
        if not expected.get('recipient'):
            errors.append('не назван ожидаемый получатель')
        trigger = expected.get('trigger')
        if not trigger or not any(all(k in edges[e] and same(edges[e][k],v)
                for k,v in trigger.items()) for e in t['branch']):
            errors.append('вход из указанного отказа не показан')
        record = t['inputs'].get('record')
        if not isinstance(record,dict) or not expected.get('record'):
            errors.append('нет снимка записи для сверки')
        else:
            for field,value in expected['record'].items():
                if field not in record or not same(record[field],value):
                    errors.append('расходится поле '+field)
            for field in expected.get('absent',[]):
                if field in record:
                    errors.append('поле присутствует · '+field)
        filters = t['inputs'].get('filters',[])
        if key[0]!='retries' and (not expected.get('filters') or
                sorted(expected['filters'])!=sorted(f['id'] for f in filters)):
            errors.append('состав отборов не совпал')
        for rule in filters:
            rule_spec=expected.get('conditions',{}).get(rule['id'])
            if not rule_spec or not rule.get('reader') or not same(rule_spec.get('when'),rule['when']) or rule_spec.get('reader')!=rule['reader']:
                errors.append('нет независимого совпадения условия и читателя · '+rule['id'])
        if t['status']=='traced':
            actions = [a for a in t['actions'] if a['recipient']==expected.get('recipient')
                       and a['accepted'] is True and a['path']]
            if not actions or not any(edges[a['path'][-1]].get('recipient')==a['recipient']
                                      and edges[a['path'][-1]].get('accept_refs') for a in actions):
                errors.append('нет привязки вызова к приёмке адресатом')
            for action in actions:
                for ref in edges[action['path'][-1]].get('accept_refs',[]):
                    evidence(ref)
        if t['status']=='unknown':
            errors.append('продолжение не установлено')
        if not errors:
            item['status']=t['status']
    result['uncovered_handlers'] = [r['id'] for r in (plan or {}).get('followup',[])
                                      if r['status']=='unreviewed']
    checked={(tuple(i['key']),i['window']) for i in result['mechanisms'].values() if i.get('key')}
    result['unmapped_cases'] = [v['key']+[w] for v in variants
        for w in (('before_send','after_send','after_effect','after_receipt') if v['key'][0]=='transfers' else ('entry',))
        if (tuple(v['key']),w) not in checked]
    return result


def claims(spec,model,active,paths,evidence):
    """Match rendered statements to an independently supplied fact, per output."""
    results=[]
    for name,fact in spec.get('facts',{}).items():
        for ref in fact.get('refs',[]):
            evidence(ref)
        formats=fact.get('outputs') or [None]
        for part in formats:
            candidates=[row for row in model.get('boundaries',{}).get('artifacts',[])
                        if row['id']==part and row.get('fact')==name]
            item=dict(fact=name,output=part,expected=fact.get('value'),status='unverified')
            results.append(item)
            if (not part or len(candidates)!=1 or not fact.get('refs') or 'value' not in fact
                    or not fact.get('version')):
                continue
            row=candidates[0]
            s=row.get('start')
            if s not in paths or not row.get('path') or not row.get('refs') or 'observed' not in row:
                continue
            for k in row['path']:
                e=model['edges'].get(k,{})
                if k not in active or e.get('src')!=s or not e.get('cases'):
                    break
                s=e['dst']
            else:
                n=model['states'][s]
                item.update(observed=row['observed'],path=paths[row['start']]+row['path'])
                if (e.get('handoff') is True and row.get('recipient')==spec.get('recipient')
                        and row.get('version')==n.get('version')==fact['version']
                        and n.get('delivery_versions',{}).get(part)==fact['version']):
                    item['status']='consistent' if same(item['observed'],fact['value']) else 'contradiction'
    return results
