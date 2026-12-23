"""Rebuild the offline scenarios with python3 -I demo/build_demo.py."""
from pathlib import Path
import json, runpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
builder = runpy.run_path(str(ROOT / 'scripts/build.py'))
STAGES = ['Запрос', 'Результат', 'Подготовка', 'Выдача']


def scenario(fixed, review=False):
    states, edges = {}, {}

    def node(key, title, count, source, condition, output, method):
        states[key] = dict(actions=title.split('|'), tip=[title.replace('|', ' и '), source, condition, output, method],
                           done=STAGES[:count], stage=STAGES[count] if count < 4 else '',
                           owner='Сервис', wake='Следующий шаг сценария', owed=['комплект'],
                           events={'Шаг': ['далее']}, checks={('Выдача только после приёмки' if review else 'Пустой ответ не попадает в комплект'): True})

    def edge(key, src, dst, label, effect):
        edges[key] = dict(src=src, dst=dst, event='Шаг', cases=['далее'], guard=label, priority=0,
                          actor='Сервис', action=' и '.join(states[src]['actions']), label=label,
                          effect=effect, proof=label, handoff=True, safe=True,
                          recovery='Вне сценария перезапуск не моделируется',
                          refs=[f'build_demo.py:{line_numbers[key]}:{line_numbers[key]}'])

    if review:
        node('prepare', 'Подготовить результат', 0, 'Заявка или замечание', 'Текущая версия', 'Результат для проверки', 'Подготовка или доработка')
        node('check', 'Проверить', 1, 'Новая версия', 'Все условия выполнены?', 'Приёмка или замечание', 'Сверка с требованиями')
        node('accept', 'Принять', 2, 'Проверка пройдена', 'Нет замечаний', 'Принятая версия', 'Фиксация решения')
        node('end', 'Выдать результат', 3, 'Принятая версия', 'Доступ подтверждён', 'Результат выдан', 'Проверка доступа получателя')
        edge('submit', 'prepare', 'check', 'Готово', 'Проверяем подготовленный результат.')
        edge('approve', 'check', 'accept', 'Принято', 'Замечаний нет. Версию можно выдать.')
        edge('give', 'accept', 'end', 'Доступ есть', 'Результат доступен получателю.')
        edge('remark', 'check', 'prepare', 'Замечание', 'Обнаружен дефект. Нужна доработка и повторная проверка.')
        states['check']['events']['Шаг'] = ['годно', 'дефект']
        edges['approve']['cases'] = ['годно']
        edges['remark']['cases'] = ['дефект']
        edges['remark']['role'] = 'legal'
        stages = ['Подготовка', 'Проверка', 'Выдача']
        for n in states.values():
            count = len(n['done'])
            n.update(done=stages[:count], stage=stages[count] if count < 3 else '', owed=['выдача'])
        states['end'].update(terminal='goal', receipt='Доступ подтверждён', events={}, owed=[])
        edges['give']['settled'] = ['выдача']
        return dict(title='Замечание', states=states, edges=edges, starts=['prepare'], stages=stages,
                    demo=['submit', 'remark'] * 2 + ['submit'], version='Учебная модель',
                    scope='Одна проверка может вернуть результат на доработку.',
                    human='Подать заявку', goal='Доступ к принятому результату',
                    basis='Номер версии не влияет на выбор следующего действия.',
                    coverage='Приёмка или обоснованное замечание при каждой проверке.',
                    limits='Нет гарантии, что очередная правка устранит все дефекты.',
                    observations='Сравнение двух проекций одного процесса.',
                    target='Выдача результата', delta='Возвращаем одно допустимое правило перехода.',
                    progress='Замечания могут возникать снова. Существует и путь к выдаче.',
                    invariants=['Выдача только после приёмки'],
                    exclude_future={'remark': dict(reason='Для сравнения считаем, что каждую версию принимают',
                                                   risk='Скрыт законный возврат на доработку')})

    node('start', 'Отправить запрос', 0, 'Заявка', 'Первый запрос', 'Ответ №1', 'Обращение к источнику')
    node('empty', 'Сохранить ответ №1', 1, 'Ответ №1', 'Файл пуст', 'Запись об отказе', 'Сохранение ответа')
    edge('request', 'start', 'empty', 'Пусто', 'Ответ №1 получен, но в нём нет результата.')
    if fixed:
        node('retry', 'Запросить заново', 1, 'Пустой ответ №1', 'Источник восстановился', 'Ответ №2', 'Повторное чтение у источника')
        node('verify', 'Проверить ответ', 1, 'Ответ №2', 'Текущий заказ', 'Пригодный результат', 'Проверка содержимого')
        node('pair', 'Подготовить файл|Подготовить описание', 2, 'Проверенный результат', 'Одна версия', 'Комплект', 'Параллельная обработка')
        node('save', 'Выдать комплект', 3, 'Оба файла', 'Дождаться обоих', 'Доступная запись', 'Запись и чтение')
        node('end', 'Комплект доступен', 4, 'Выдача', 'Проверен доступ', 'Выдача', 'Чтение обоих файлов')
        states['end'].update(terminal='goal', receipt='Оба файла доступны', events={}, owed=[])
        edge('back', 'empty', 'retry', 'Источник доступен', 'Источник восстановился. Пустой ответ не закрывает заказ.')
        edge('fresh', 'retry', 'verify', 'Ответ №2', 'Второй запрос принёс новый ответ. Проверяем содержимое.')
        edge('valid', 'verify', 'pair', 'Результат есть', 'Ответ №2 содержит результат. Готовим оба файла одной версии.')
        edge('join', 'pair', 'save', 'Оба готовы', 'Файл и описание готовы. Можно сохранить комплект.')
        edge('give', 'save', 'end', 'Доступ есть', 'Файл и описание доступны в комплекте.')
        edges['give']['settled'] = ['комплект']
        trace = ['request', 'back', 'fresh', 'valid', 'join', 'give']
    else:
        node('read', 'Прочитать ответ №1', 1, 'Сохранённый ответ', 'Источник уже доступен', 'Старые данные', 'Чтение из памяти')
        node('reject', 'Проверить вложение', 1, 'Ответ №1', 'Нужен результат', 'Отказ', 'Проверка содержимого')
        edge('back', 'empty', 'read', 'Источник доступен', 'Источник восстановился. Сервис снова открывает старый ответ.')
        edge('old', 'read', 'reject', 'Ответ №1', 'В ответе №1 по-прежнему нет результата.')
        edge('repeat', 'reject', 'read', 'Снова пусто', 'Сервис вернулся к ответу №1. Новый запрос не отправлен.')
        trace = ['request', 'back'] + ['old', 'repeat'] * 3

    return dict(title='После исправления' if fixed else 'До исправления', states=states, edges=edges,
                starts=['start'], stages=STAGES, demo=trace, version='Учебная модель',
                scope='Пустой ответ вызывает новый запрос после восстановления источника.' if fixed else
                      'Источник вернётся в строй. Что произойдёт с пустым ответом?',
                human='Отправить запрос', goal='Получатель открыл оба файла',
                basis='Один заказ, первый ответ пуст, источник восстановлен к следующему шагу.',
                coverage='Сравнение двух правил повторной обработки одного отказа.',
                limits='Новый запрос успешен, остальные операции завершаются. Другие сбои не моделируются.',
                observations='Демонстрация на графе без обращения к реальному сервису.',
                target='Получить результат после временного сбоя.',
                delta='Получен новый ответ.' if fixed else 'После отказа нужно заново запросить результат.',
                progress='Путь конечен при заданных допущениях.' if fixed else
                         'После трёх возвратов показ остановлен. У самого цикла нет выхода.',
                invariants=['Пустой ответ не попадает в комплект'])


line_numbers = {line.strip().split("'")[1]: i for i, line in enumerate(Path(__file__).read_text().splitlines(), 1)
                if line.strip().startswith("edge('")}
data, reports, images = [], [], []
for index, model in enumerate([scenario(False), scenario(True), scenario(False, review=True)]):
    result, report = builder['analyze'](model, HERE)
    assert not (result['issues'] or result['unsafe'] or result['unknown'])
    entry = model['starts'][0]
    assert (entry in result['can']) == (index != 0)
    assert (entry in result['must']) == (index == 1)
    if index == 2:
        assert result['suffix']['must'] == result['reachable']
        assert 'remark' in result['suffix']['protected']
        assert entry in result['suffix']['restore']['remark']['lost']
        baseline = ['submit', 'approve', 'give']
        state = entry
        for key in baseline:
            assert key in result['active'] and key not in model['exclude_future']
            assert model['edges'][key]['src'] == state
            state = model['edges'][key]['dst']
        assert model['states'][state]['terminal'] == 'goal'
        result['baseline'] = baseline
    data.append(result)
    reports.append(report)
    images.append([builder['svg'](result, mobile) for mobile in (False, True)])

# The fourth scene animates a proof over all paths, not a single execution.
assets = ROOT / 'assets'
album = json.loads((assets / 'example.json').read_text())[0]
tree = json.loads((assets / 'refinement.json').read_text())
first, light, *files = tree['children']
tree['children'] = [
    dict(id='Вход', entries=['start'], exits=['open'], basis=first['basis'], children=[first]),
    light,
    dict(id='Выдача', entries=['pair'], exits=[], basis='Оба файла из одного значения', children=files)]
album.update(title='Раскрытие', refinement=tree, version='Учебная модель · [example.py](../assets/example.py)')
proof, report = builder['analyze'](album, assets)
groups = proof['refinement']['groups']
assert all(groups[g['id']]['consistent'] for g in tree['children'])
assert proof['must'] == proof['reachable'] and not (proof['issues'] or proof['unsafe'] or proof['unknown'])
proof['layers'] = [[child['state'] for child in group['children']] for group in tree['children']]
proof['waves'] = [[s for s, rank in proof['rank'].items() if rank == r]
                  for r in sorted(set(proof['rank'].values()))]
data.append(proof)
reports.append(report)
images.append([None, None])  # responsive hierarchy drawn by the player

transfer = runpy.run_path(str(HERE / 'gap.py'))['transfer']
coarse, before_report = builder['analyze'](transfer(False), HERE)
gap, after_report = builder['analyze'](transfer(True), HERE)
assert coarse['must'] == coarse['reachable'] and not coarse['issues']
assert gap['no_path'] == ['lost'] and gap['must'] == ['end', 'sent']
assert gap['refinement']['counterexamples']['strict']['prefix'] == gap['model']['demo']
assert gap['refinement']['groups']['Файл']['consistent']
assert 'start' in gap['can'] and 'start' not in gap['must']
gap['coarse'] = coarse
data.append(gap)
reports.extend([before_report, after_report])
images.append([None, None])

template = (HERE / 'player.html').read_text()
template = template.replace('/*CSS*/', (HERE / 'compare.css').read_text())
template = template.replace('/*JS*/', (HERE / 'gap.js').read_text() + '\n' + (HERE / 'proof.js').read_text() + '\n' + (HERE / 'compare.js').read_text())
payload = builder['dump']([data, images]).replace('<', r'\u003c')
(HERE / 'index.html').write_text(template.replace('/*DATA*/', payload))
(HERE / 'map.svg').write_text(images[2][0])
(HERE / 'report.md').write_text('\n\n---\n\n'.join(reports))
