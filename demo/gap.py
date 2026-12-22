"""Two finite descriptions of the same illustrative file transfer."""
from pathlib import Path


def transfer(expanded):
    stages = ['Заявка', 'Передача', 'Доступ']
    rule = 'Выдача только после чтения файла'
    states, edges = {}, {}

    def state(key, label, count, fact, wake):
        states[key] = dict(actions=[label], done=stages[:count], stage=(stages+[''])[count],
                           events={}, owner='Сервис' if wake else '', wake=wake,
                           owed=['файл'], checks={rule: True},
                           tip=[label, fact, 'Одна заявка', fact, wake or 'Нет механизма продолжения'])

    def route(key, src, dst, label, effect):
        states[src]['events'].setdefault('Шаг', []).append(label)
        edges[key] = dict(src=src, dst=dst, event='Шаг', cases=[label], priority=0,
                          guard=label, label=label, actor='Сервис', action=label, effect=effect,
                          proof=states[dst]['tip'][1], recovery=states[dst]['wake'] or 'Нет подхвата',
                          handoff=dst != 'lost', safe=True, settled=['файл'] if dst == 'end' else [],
                          refs=[f'gap.py:{lines[key]}:{lines[key]}'])

    state('start', 'Заявка принята', 1, 'Файл готов к отправке', 'Обход ожидающих заявок')
    state('sent', 'Файл передан', 2, 'Хранилище приняло файл', 'Проверка доступа получателя')
    state('end', 'Файл доступен', 3, 'Получатель прочитал файл', 'Проверка чтения')
    states['end'].update(terminal='goal', receipt='Чтение подтверждено', owed=[])
    if expanded:
        state('flag', 'Отметка записана', 1, 'В журнале «отправлено», файл ещё у отправителя', 'Текущий процесс')
        state('lost', 'Отправка пропущена', 1, 'После перезапуска обход пропускает отмеченную заявку', '')
        route('mark', 'start', 'flag', 'Записать отметку', 'Запись сохранена до передачи')
        route('send', 'flag', 'sent', 'Без сбоя', 'Файл принят хранилищем')
        route('crash', 'flag', 'lost', 'Обрыв и перезапуск', 'Обход доверяет отметке и пропускает заявку')
    else:
        route('dispatch', 'start', 'sent', 'Отправить файл', 'Запись и передача считаются неделимыми')
    route('read', 'sent', 'end', 'Проверить доступ', 'Файл прочитан')
    model = dict(title='Скрытый разрыв' if expanded else 'Отправка до раскрытия',
                 states=states, edges=edges, starts=['start'], stages=stages, invariants=[rule],
                 demo=['mark', 'crash'] if expanded else ['dispatch', 'read'],
                 version='Учебная модель · [gap.py](gap.py)', scope='Одна принятая заявка',
                 human='Запросить файл', goal='Получатель прочитал файл',
                 basis='Один файл, одна отметка и один возможный обрыв',
                 coverage='Оба исхода после записи' if expanded else 'Только неделимая отправка',
                 limits='Принятый файл доступен для чтения. Других отказов нет.',
                 observations='Расчёт на учебном графе', target='Подтвердить доступ к файлу',
                 delta='После перезапуска нужна сверка фактической передачи.' if expanded else 'Раскрыть отправку.',
                 progress='Обход не возвращает отмеченные заявки в работу.' if expanded else 'Два перехода до цели.')
    if expanded:
        def leaf(s, outcomes):
            return dict(id=s, state=s, outcomes=outcomes, basis=states[s]['tip'][1])
        model['refinement'] = dict(id='Файл', entries=['start'], exits=[], basis=model['goal'], children=[
            leaf('start', {'mark':['flag','Запись сохранена до передачи']}),
            dict(id='Передача', entries=['flag'], exits=['read'], basis='Отметка переживает обрыв', children=[
                leaf('flag', {'send':['sent','Файл принят хранилищем'],
                              'crash':['lost','Обход доверяет отметке и пропускает заявку']}),
                leaf('lost', {}), leaf('sent', {'read':['end','Файл прочитан']})]),
            leaf('end', {})])
    return model


lines = {line.strip().split("'")[1]: i for i, line in enumerate(Path(__file__).read_text().splitlines(), 1)
         if line.strip().startswith("route('")}
