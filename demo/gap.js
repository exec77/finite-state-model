// Two projections. Revealing a branch is an audit step, not a workflow event.
const gapStory=[
  ['До раскрытия · Отправка за один шаг','Схема считает запись отметки и передачу файла одной операцией.'],
  ['Все пути ведут к выдаче','На укрупнённой схеме после отправки остаётся только подтвердить доступ.'],
  ['↓ Раскрываем отправку','Сервис сначала сохраняет «отправлено». Сам файл в этот момент ещё у отправителя.'],
  ['Штатный путь','Если работа продолжается, хранилище принимает файл. Получатель может его открыть.'],
  ['Что, если остановиться здесь?','Вернёмся к моменту между записью и отправкой. При обрыве отметка сохранится.'],
  ['Обрыв → перезапуск','Обход видит «отправлено» и пропускает заявку. В хранилище файла нет.'],
  ['Тупик · Нет следующего действия','Сервис снова работает. Никто не сверяет передачу и не ставит заявку в очередь.'],
  ['↑ Проверяем от результата','Доступ подтверждён. В этой модели все уже принятые хранилищем файлы доходят до получателя.'],
  ['↑ Проверка остановилась на развилке','Из двух исходов только один ведёт к выдаче. Гарантию нельзя перенести на вход.'],
  ['Выдача возможна, но не неизбежна','Достаточно одного обрыва. Отметка осталась, файл не передан, автоматического подхвата нет.']
]
function gapMap(mobile){
  const [w,h]=mobile?[370,500]:[1120,382]
  const pos=mobile?{start:[98,45],flag:[98,167],sent:[98,323],end:[98,455],lost:[280,267]}:
    {start:[114,124],flag:[414,124],sent:[708,124],end:[1006,124],lost:[414,306]}
  const labels={start:['Заявка','принята'],flag:['Записано','«отправлено»'],sent:['Файл','передан'],end:['Файл','доступен'],lost:['Отправка','пропущена']}
  const txt=(x,y,t)=>`<text x="${x}" y="${y}" text-anchor="middle">${t}</text>`
  const paths=mobile?{
    dispatch:['M98 76V290',167,202,'Отправить файл'],mark:['M98 76V134',161,97,'Запись'],
    send:['M98 198V290',142,249,'Без сбоя'],read:['M98 354V422',175,393,'Проверка доступа'],
    crash:['M174 167H280V234',280,151,'Обрыв']
  }:{
    dispatch:['M210 124H610',410,107,'Отправить файл'],mark:['M210 124H316',263,108,'Запись'],
    send:['M510 124H610',560,108,'Без сбоя'],read:['M804 124H908',856,108,'Проверка'],
    crash:['M414 160V268',460,218,'Обрыв']
  }
  let html=`<svg class="proof gap" viewBox="0 0 ${w} ${h}" xmlns="http://www.w3.org/2000/svg" aria-label="Передача файла до и после раскрытия">
    <defs><marker id="arrow" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="context-stroke"/></marker></defs>
    <g class="zone" id="scope">`+(mobile?
      '<rect x="4" y="106" width="362" height="272" rx="14"/>'+txt(280,128,'Отправка'):
      '<rect x="284" y="23" width="552" height="344" rx="18"/>'+txt(560,58,'Отправка'))+'</g>'
  for(const [k,[path,x,y,label]] of Object.entries(paths)){
    html+=`<g class="edge" id="e_${k}"><path d="${path}" marker-end="url(#arrow)"/>${txt(x,y,label)}</g>`
  }
  const [a,b]=mobile?[76,31]:[96,36]
  for(const [s,[x,y]] of Object.entries(pos)){
    html+=`<g class="node s_${s}" id="in${s}"><rect x="${x-a}" y="${y-b}" width="${2*a}" height="${2*b}" rx="10"/>`+
      txt(x,y-4,labels[s][0])+txt(x,y+17,labels[s][1])+'</g>'
  }
  return html+'<g id="dead">'+(mobile?txt(280,322,'Нет выхода'):txt(609,312,'Тупик · нет подхвата'))+'</g></svg>'
}

function gapFrame(){
  const coarse=i<2, revealed=i>=5, reverse=i>=7
  const graph=coarse?d.coarse:d
  const bad=new Set(m.demo.map(k=>'e_'+k))
  const visible=(id,yes)=>$(id).style.visibility=yes?'visible':'hidden'
  visible('scope',!coarse)
  visible('inflag',!coarse)
  visible('inlost',revealed)
  visible('dead',i>=6)
  const current=['start','end','flag','end','flag','lost','lost','sent','flag','start'][i]
  for(const s in m.states){
    const g=$('in'+s)
    g.classList.toggle('now',s===current&&i!==1&&i!==3&&i!==9)
    g.classList.toggle('done',i===1||i===3&&s!=='lost'||reverse&&d.must.includes(s))
    g.classList.toggle('risk',i>=8&&d.can.includes(s)&&!d.must.includes(s))
    g.classList.toggle('broken',d.no_path.includes(s)&&revealed)
  }
  for(const k of Object.keys({...d.coarse.model.edges,...m.edges})){
    const id='e_'+k,g=$(id)
    visible(id,graph.active.includes(k)&&(k!=='crash'||revealed))
    const {src,dst}=graph.model.edges[k]||{}
    g.classList.toggle('done',i===1||i===3||reverse&&d.must.includes(dst)&&k!=='mark')
    g.classList.toggle('broken',revealed&&bad.has(id))
    g.classList.toggle('flying',playing&&(
      i===1||i===2&&k==='mark'||i===3&&k!=='mark'||i===5&&bad.has(id)||i===7&&k==='read'||i===8&&src==='flag'))
  }
  svg.classList.toggle('reverse',reverse)
  const ratio=(g,k)=>g[k].length+' / '+g.reachable.length
  $('stats').textContent=coarse?'Неизбежность  '+ratio(graph,'must'):!revealed?'Отправка · два действия':!reverse?'Обнаружен тупик':
    'Путь есть  '+ratio(d,'can')+'\nНеизбежность  '+ratio(d.coarse,'must')+' → '+ratio(d,'must')
  const [title,detail]=gapStory[i]
  $('tag').textContent=title
  $('tag').className=reverse&&i!==7||i===5||i===6?'blocked':i===1||i===3?'success':''
  $('detail').textContent=detail
  camera()
}
