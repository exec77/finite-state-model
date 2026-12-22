// Fixed coordinates keep the overview stable as successive levels appear.
function proofMap(mobile){
  const w=mobile?370:1320, h=mobile?555:350
  const names={start:['Принять','снимок'],check:['Проверить','яркость'],fix:['Поднять','до 128'],again:['Проверить','повторно'],pair:['Оригинал','+ миниатюра'],save:['Записать','в альбом'],end:['Комплект','доступен']}
  const labels=['Приём','Яркость','Выдача']
  const order=d.layers.flat()
  const pos=Object.fromEntries(order.map((s,j)=>[s,mobile?[192,104+64*j+18*d.layers.findIndex(l=>l.includes(s))]:[105+j*185,237]]))
  const card=(x,y,width,height)=>`<rect x="${x-width/2}" y="${y-height/2}" width="${width}" height="${height}" rx="10"/>`
  const text=(x,y,t)=>`<text x="${x}" y="${y}" text-anchor="middle">${t}</text>`
  let html=`<svg class="proof" viewBox="0 0 ${w} ${h}" xmlns="http://www.w3.org/2000/svg" aria-label="Раскрытие выдачи снимка и проверка рангов">
  <defs><marker id="arrow" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="context-stroke"/></marker></defs>`
  html+='<g id="objective" class="summary">'+card(w/2,31,306,46)+text(w/2,37,'Снимок и миниатюра доступны')+'</g>'
  let previousY
  d.layers.forEach((layer,j)=>{
    const a=pos[layer[0]],b=pos[layer.at(-1)],x=(a[0]+b[0])/2,y=(a[1]+b[1])/2
    const stem=j ? 'M43 '+(previousY+20)+'V'+(y-20) : 'M185 54V64H43V84'
    previousY=y
    const spine=mobile?stem:'M660 54V78H'+x+'V97'
    html+=`<g id="branch${j}" class="summary"><path d="${spine}"/>`+
      (mobile?card(43,y,82,40)+text(43,y+5,labels[j]):card(x,118,162,42)+text(x,124,labels[j]))+'</g>'
    const frame=mobile?card(193,y,205,b[1]-a[1]+60):card(x,248,b[0]-a[0]+174,178)
    html+=`<g id="zone${j}" class="zone">${frame}<path d="${mobile?'M84 '+y+'h7':'M'+x+' 139v20'}"/></g>`
  })
  for(const key of d.active){
    const e=m.edges[key],[x,y]=pos[e.src],[a,b]=pos[e.dst]
    let path=mobile?`M${x} ${y+22}V${b-24}`:`M${x+72} ${y}H${a-74}`,label=''
    if(key==='good'){
      path=mobile?`M${x+88} ${y}H320V${b}H${a+90}`:`M${x} ${y+32}V308H${a}V${b+34}`
      label=mobile?text(341,(y+b)/2,'Норма'):text((x+a)/2,330,'Норма')
    }
    if(key==='bad')label=mobile?text(x+42,y+37,'Темно'):text((x+a)/2,y-48,'Темно')
    html+=`<g id="e_${key}" class="edge"><path d="${path}" marker-end="url(#arrow)"/>${label}</g>`
  }
  for(const s of order){
    const [x,y]=pos[s],r=d.rank[s],bx=x+(mobile?77:62),by=y-(mobile?16:27)
    html+=`<g class="node s_${s}" id="in${s}">`+card(x,y,mobile?176:144,mobile?44:64)+
      (mobile?text(x,y+5,names[s].join(' ')):text(x,y-3,names[s][0])+text(x,y+18,names[s][1]))+
      `<g class="rank"><circle cx="${bx}" cy="${by}" r="12"/>${text(bx,by+5,r)}</g></g>`
  }
  return html+'</svg>'
}

function proofFrame(){
  const depth=d.layers.length,first=depth+2
  const wave=i-first, final=i===lastFrame()
  const certified=new Set(d.waves.slice(0,Math.max(0,wave+1)).flat())
  const visible=new Set(d.layers.slice(0,Math.max(0,i-1)).flat())
  const mark=(id,seen,done,now)=>{
    const g=$(id)
    g.style.visibility=seen?'visible':'hidden'
    g.classList.toggle('done',done)
    g.classList.toggle('now',now)
  }
  mark('objective',true,final,!i)
  d.layers.forEach((layer,j)=>{
    const ok=layer.every(s=>certified.has(s))
    mark('branch'+j,i>0,ok,i===1||i===j+2)
    mark('zone'+j,i>=j+2,ok,i===j+2)
    for(const s of layer)mark('in'+s,visible.has(s),certified.has(s),i===j+2||d.waves[wave]?.includes(s)===true)
  })
  for(const key of d.active){
    const {src,dst}=m.edges[key]
    mark('e_'+key,visible.has(src)&&visible.has(dst),certified.has(src),false)
    $('e_'+key).classList.toggle('flying',playing&&!!d.waves[wave]?.includes(src))
  }
  let [title,detail]=[
    ['Цель · Выдать снимок','Play раскроет этапы до отдельных действий, затем проверит все пути от результата к входу.'],
    ['↓ Три этапа','Для одного снимка нужны приём, проверка яркости и выдача двух файлов.'],
    ['↓ Приём','Вход учебной модели — один пиксель с яркостью от 0 до 255.'],
    ['↓ Яркость','Тёмный снимок исправляем один раз. После коррекции яркость равна порогу 128.'],
    ['↓ Выдача','Обе ветви сходятся. Ждём оригинал и миниатюру, сохраняем их и проверяем доступ.']
  ][i]||[]
  if(wave>=0&&!final){
    const s=d.waves[wave][0]
    title='↑ Ранг '+d.rank[s]+' · '+m.states[s].actions.join(' + ')
    detail={
      end:'Ранг 0 у цели. Получатель видит оба файла. Теперь идём против стрелок.',
      save:'После записи доступ подтверждён. До цели остаётся один переход.',
      pair:'Обе задачи завершаются по условию модели. Только вместе они дают комплект.',
      again:'После коррекции яркость равна 128. Повторная проверка ведёт к созданию файлов.',
      fix:'Коррекция всегда приводит к перепроверке. Обратной петли нет.',
      check:`Обе ветви доказаны. Берём больший ранг и прибавляем один. 1 + max(${d.rank.pair}, ${d.rank.fix}) = ${d.rank.check}.`,
      start:'Все продолжения ведут к цели. Число у узла показывает максимум оставшихся переходов.'
    }[s]
  }
  if(final){
    title='✓ Выдача неизбежна в этой модели'
    detail='От входа до цели не более '+d.rank[m.starts[0]]+' переходов. Предполагаем, что задачи завершаются и обработка не прерывается.'
  }
  $('tag').textContent=title
  $('tag').className=final?'success':''
  $('detail').textContent=detail
  $('stats').textContent=wave<0?'Раскрыто этапов  '+Math.max(0,i-1)+' / '+depth:
    'Путь есть  '+d.can.length+' / '+d.reachable.length+'\nНеизбежность доказана  '+certified.size+' / '+d.reachable.length
  camera()
}
