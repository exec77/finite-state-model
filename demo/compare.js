const $=id=>document.getElementById(id), box=$('box'),tip=$('tip')
const narrow=matchMedia('(max-width:740px)')
const hashes=['#overview','#recovery','#remark','#refinement','#gap']
let d,m,svg,W,H,i=0,timer,playing=false,rate=1,fit=true,z=1,mode=0
function show(s,c){svg.querySelectorAll('.s_'+s).forEach(g=>g.classList.add(c))}
function clearTip(){tip.hidden=true;svg.querySelectorAll('.hot,.incoming,.outgoing').forEach(g=>g.classList.remove('hot','incoming','outgoing'))}
function inspect(g,s){
 clearTip();show(s,'hot')
 const graph=d.coarse&&i<2?d.coarse:d
 graph.active.forEach(k=>{const e=graph.model.edges[k];if(e.src===s)$('e_'+k).classList.add('outgoing');if(e.dst===s)$('e_'+k).classList.add('incoming')})
 tip.replaceChildren()
 m.states[s].tip.forEach((v,j)=>{let r=document.createElement('div'),b=document.createElement('b');b.textContent=['G · Цель и описание','I · Вход','C · Ограничения','O · Выход','M · Механизм'][j]+'  ';r.append(b,v);tip.append(r)})
 tip.hidden=false
 let a=g.getBoundingClientRect()
 tip.style.left=Math.max(5,Math.min(innerWidth-tip.offsetWidth-5,a.left))+'px'
 tip.style.top=Math.max(5,Math.min(innerHeight-tip.offsetHeight-5,a.bottom+10+tip.offsetHeight<innerHeight?a.bottom+10:a.top-tip.offsetHeight-10))+'px'
}
function camera(){
 let nodes=[...svg.querySelectorAll('.node.now,.summary.now')].map(g=>g.getBoundingClientRect())
 if(fit||!nodes.length)return
 const b=box.getBoundingClientRect(),mid=(a,c)=>(Math.min(...nodes.map(n=>n[a]))+Math.max(...nodes.map(n=>n[c])))/2
 box.scrollTo({left:box.scrollLeft+mid('left','right')-b.left-box.clientWidth/2,top:box.scrollTop+mid('top','bottom')-b.top-box.clientHeight/2,behavior:playing?'smooth':'instant'})
}
function size(){
 if(fit)z=Math.min(1.65,(box.clientWidth-2)/W,(box.clientHeight-2)/H)
 svg.style.width=W*z+'px';svg.style.height=H*z+'px';$('fit').setAttribute('aria-pressed',String(fit))
 if(fit)box.scrollTo({left:0,top:0,behavior:'instant'});else camera()
}
// A model change restarts the trace at its entry, without a fictitious edge.
function lastFrame(){
  if(d.coarse)return gapStory.length-1
  return d.waves ? d.layers.length+2+d.waves.length : m.demo.length+(d.baseline?d.baseline.length+1:0)
}
function render(){
  clearTip()
  const last=i===lastFrame()
  $('prev').disabled=!i
  $('next').disabled=last
  $('play').textContent=playing?'Ⅱ Пауза':last?'↻ Повтор':i?'▶ Далее':'▶ Play'
  if(d.coarse)return gapFrame()
  if(d.waves)return proofFrame()
  const boundary=d.baseline ? d.baseline.length+1 : 0
  const before=i<boundary
  const trace=before?d.baseline:m.demo
  const steps=trace.slice(0,before?i:i-boundary)
  let state=m.starts[0]
  svg.querySelectorAll('g').forEach(g=>g.classList.remove('done','now','flying','returning'))
  for(const key of steps){
    show(state,'done')
    $('e_'+key).classList.add('done')
    state=m.edges[key].dst
  }
  show(state,'now')
  const key=steps.at(-1)
  if(playing&&key)$('e_'+key).classList.add('flying')
  const count=k=>steps.filter(x=>x===k).length
  const node=m.states[state]
  let title=node.actions.join(' + '),detail=key?m.edges[key].effect:m.scope
  let stats='',color=''
  if(d.baseline){
    const edge=$('e_remark')
    edge.style.visibility=before?'hidden':'visible'
    if(!before)edge.classList.add('returning')
    const total=d.reachable.length,initial=d.suffix.must.length
    const calc=before?d.suffix:d
    const ratio=count=>count+'/'+total
    stats='Достижимость  '+ratio(calc.can.length)+' состояний\nНеизбежность  '+ratio(initial)+(before?'':' → '+ratio(calc.must.length))
    title=before?'Без замечания · '+title:'С замечанием · '+title
    if(!i)detail='Сначала проверка всегда заканчивается приёмкой. Затем вернём одно правило.'
    if(before&&state==='end'){detail='Приёмка обязательна. Все пути ведут к выдаче.';color='success'}
    if(!before&&!key)detail='Новый проход. Проверка может вернуть результат на доработку.'
    if(!before&&key==='remark')detail='Замечание №'+count('remark')+'. После правки проверку нужно пройти снова.'
    if(last){
      title='Выдача достижима, но не неизбежна'
      detail='Путь к приёмке остался. Если дефекты возникают снова, доработка может повторяться бесконечно.'
      color='blocked'
    }
  }else{
    stats='Запросов: '+(count('request')+count('fresh'))+'   ·   Повторных чтений: '+count('old')+'\nЭтапов: '+node.done.length+' / '+m.stages.length
    if(count('repeat'))$('e_repeat').classList.add('returning')
    if(last&&!mode){
      title='Три круга без нового запроса'
      detail='Источник доступен. Чтение ответа №1 может продолжаться бесконечно.'
      color='blocked'
    }else if(last)color='success'
  }
  $('tag').textContent=title
  $('tag').className=color
  $('detail').textContent=detail
  $('stats').textContent=stats
  camera()
}
function stop(){playing=false;clearTimeout(timer)}
function schedule(){
  clearTimeout(timer)
  if(playing)timer=setTimeout(()=>{
    i++
    if(i===lastFrame())stop()
    render()
    schedule()
  },1800/rate)
}
function draw(){
  box.classList.toggle('hierarchy',!!(d.waves||d.coarse))
  $('paper').innerHTML=d.coarse?gapMap(narrow.matches):d.waves?proofMap(narrow.matches):images[mode][+narrow.matches]
  svg=$('paper').firstElementChild
  W=svg.viewBox.baseVal.width
  H=svg.viewBox.baseVal.height
  for(const s in m.states)svg.querySelectorAll('.node.s_'+s).forEach(g=>{
    g.setAttribute('tabindex','0')
    g.setAttribute('aria-label',m.states[s].actions.join(', '))
    for(const ev of ['mouseenter','focus','click'])g.addEventListener(ev,()=>inspect(g,s))
    g.onmouseleave=g.onblur=clearTip
  })
  render()
  size()
}
function choose(j){
  stop()
  mode=j
  i=0
  d=data[j]
  m=d.model
  Array.from($('scenarios').children).forEach((el,k)=>el.setAttribute('aria-pressed',String(j===k)))
  draw()
}
data.forEach(({model},j)=>{
  const button=document.createElement('button')
  button.textContent=model.title
  button.onclick=()=>{if(location.hash===hashes[j])choose(j);else location.hash=hashes[j]}
  $('scenarios').append(button)
})
$('play').onclick=()=>{
  if(playing)stop()
  else{if($('next').disabled)i=0;playing=true}
  render()
  schedule()
}
$('prev').onclick=()=>{stop();i--;render()}
$('next').onclick=()=>{stop();i++;render()}
$('rate').onclick=()=>{rate=rate===4?.5:rate*2;$('rate').textContent=rate+'×';schedule()}
$('fit').onclick=()=>{fit=true;size()}
for(const [id,k] of [['plus',1.3],['minus',1/1.3]])$(id).onclick=()=>{
  z=Math.min(6,Math.max(.05,k>1&&fit?Math.max(.88,z*k):z*k))
  fit=false
  size()
}
document.addEventListener('keydown',e=>{if(e.key==='Escape')clearTip()})
document.addEventListener('pointerdown',e=>{if(!e.target.closest('.node,#tip'))clearTip()})
narrow.onchange=draw
window.onhashchange=()=>choose(Math.max(0,hashes.indexOf(location.hash)))
window.onhashchange()
new ResizeObserver(size).observe(box)
