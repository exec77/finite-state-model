"""Rebuild both offline scenarios with python3 -I demo/build_demo.py."""
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
builder = runpy.run_path(str(ROOT / 'scripts/build.py'))
STAGES = ['Запрос', 'Снимок', 'Два файла', 'Альбом']


def scenario(fixed):
    states, edges = {}, {}

    def node(key, title, count, source, condition, output, method):
        states[key] = dict(actions=title.split('|'), tip=[title.replace('|', ' и '), source, condition, output, method],
                           done=STAGES[:count], stage=STAGES[count] if count < 4 else '',
                           owner='Фотоателье', wake='Следующий шаг сценария', owed=['альбом'],
                           events={'Шаг': ['далее']}, checks={'Пустой ответ не попадает в альбом': True})

    def edge(key, src, dst, label, effect):
        edges[key] = dict(src=src, dst=dst, event='Шаг', cases=['далее'], guard=label, priority=0,
                          actor='Фотоателье', action=' и '.join(states[src]['actions']), label=label,
                          effect=effect, proof=label, handoff=True, safe=True,
                          recovery='Вне сценария перезапуск не моделируется',
                          refs=[f'build_demo.py:{line_numbers[key]}:{line_numbers[key]}'])

    node('start', 'Запросить снимок', 0, 'Заказ на снимок', 'Первый запрос', 'Ответ №1', 'Обращение к источнику')
    node('empty', 'Сохранить ответ №1', 1, 'Ответ №1', 'Файл пуст', 'Запись об отказе', 'Сохранение ответа')
    edge('request', 'start', 'empty', 'Пусто', 'Ответ №1 получен, но в нём нет снимка.')
    if fixed:
        node('retry', 'Запросить заново', 1, 'Пустой ответ №1', 'Источник восстановился', 'Ответ №2', 'Повторное чтение у источника')
        node('verify', 'Проверить снимок', 1, 'Ответ №2', 'Текущий заказ', 'Пригодный снимок', 'Проверка содержимого')
        node('pair', 'Создать оригинал|Создать миниатюру', 2, 'Проверенный снимок', 'Одна версия', 'Комплект', 'Параллельная обработка')
        node('save', 'Записать в альбом', 3, 'Оба файла', 'Дождаться обоих', 'Доступная запись', 'Запись и чтение')
        node('end', 'Снимок доступен', 4, 'Альбом', 'Проверен доступ', 'Выдача', 'Чтение обоих файлов')
        states['end'].update(terminal='goal', receipt='Оба файла доступны', events={}, owed=[])
        edge('back', 'empty', 'retry', 'Источник доступен', 'Источник восстановился. Пустой ответ не закрывает заказ.')
        edge('fresh', 'retry', 'verify', 'Ответ №2', 'Второй запрос принёс новый ответ. Проверяем содержимое.')
        edge('valid', 'verify', 'pair', 'Снимок есть', 'Ответ №2 содержит снимок. Готовим оба файла одной версии.')
        edge('join', 'pair', 'save', 'Оба готовы', 'Оригинал и миниатюра готовы. Можно сохранить комплект.')
        edge('give', 'save', 'end', 'Доступ есть', 'Оригинал и миниатюра доступны в альбоме.')
        edges['give']['settled'] = ['альбом']
        trace = ['request', 'back', 'fresh', 'valid', 'join', 'give']
    else:
        node('read', 'Прочитать ответ №1', 1, 'Сохранённый ответ', 'Источник уже доступен', 'Старые данные', 'Чтение из памяти')
        node('reject', 'Проверить вложение', 1, 'Ответ №1', 'Нужен снимок', 'Отказ', 'Проверка содержимого')
        edge('back', 'empty', 'read', 'Источник доступен', 'Источник восстановился. Сервис снова открывает старый ответ.')
        edge('old', 'read', 'reject', 'Ответ №1', 'В ответе №1 по-прежнему нет снимка.')
        edge('repeat', 'reject', 'read', 'Снова пусто', 'Сервис вернулся к ответу №1. Новый запрос не отправлен.')
        trace = ['request', 'back'] + ['old', 'repeat'] * 3

    return dict(title='После исправления' if fixed else 'До исправления', states=states, edges=edges,
                starts=['start'], stages=STAGES, demo=trace, version='Учебная модель',
                scope='Пустой ответ вызывает новый запрос после восстановления источника.' if fixed else
                      'Источник вернётся в строй. Что произойдёт с пустым ответом?',
                human='Запросить снимок', goal='Оба файла доступны в альбоме',
                basis='Один заказ, первый ответ пуст, источник восстановлен к следующему шагу.',
                coverage='Сравнение двух правил повторной обработки одного отказа.',
                limits='Новый запрос успешен, остальные операции завершаются. Другие сбои не моделируются.',
                observations='Демонстрация на графе без обращения к реальному сервису.',
                target='Получить снимок после временного сбоя.',
                delta='Получен новый ответ.' if fixed else 'После отказа нужно заново запросить снимок.',
                progress='Путь конечен при заданных допущениях.' if fixed else
                         'После трёх возвратов показ остановлен. У самого цикла нет выхода.',
                invariants=['Пустой ответ не попадает в альбом'])


line_numbers = {line.strip().split("'")[1]: i for i, line in enumerate(Path(__file__).read_text().splitlines(), 1)
                if line.strip().startswith("edge('")}
data, reports, images = [], [], []
for fixed in (False, True):
    result, report = builder['analyze'](scenario(fixed), HERE)
    assert not (result['issues'] or result['unsafe'] or result['unknown'])
    assert ('start' in result['can']) == ('start' in result['must']) == fixed
    data.append(result)
    reports.append(report)
    images.append([builder['svg'](result, mobile) for mobile in (False, True)])

template = (ROOT / 'assets/view.html').read_text()
template = template.replace('</style>', (HERE / 'compare.css').read_text() + '</style>')
template = template.replace('\n camera()\n}', '\n compare()\n camera()\n}')
template = template.replace('</script>', (HERE / 'compare.js').read_text() + '</script>')
template = template.replace('Карта процесса', 'Фотоателье · Почему повтор не помогает')
payload = builder['dump']([data, images]).replace('<', r'\u003c')
(HERE / 'index.html').write_text(template.replace('/*DATA*/', payload))
(HERE / 'map.svg').write_text(images[0][0])
(HERE / 'report.md').write_text('\n\n---\n\n'.join(reports))
