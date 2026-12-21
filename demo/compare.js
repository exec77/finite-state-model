
// Both counters come from the actual prefix of the selected trace.
const choices=document.createElement('nav')
choices.id='scenarios'
choices.setAttribute('aria-label','Сценарии')
$('mode').hidden=true
$('mode').after(choices)
const stats=document.createElement('div')
stats.id='stats'
$('progress').append(stats)
$('summary').setAttribute('aria-live','polite')
function choose(j){
  $('mode').value=String(j)
  load(j)
  $('summary').hidden=false
  $('hide').textContent='⌃'
  size()
}
data.forEach(({model},j)=>{
  const button=document.createElement('button')
  button.textContent=model.title
  button.onclick=()=>choose(j)
  choices.append(button)
})
function compare(){
  if(!document.getElementById('scenarios'))return
  const fixed=d===data[1],steps=m.demo.slice(0,i)
  const countSteps=k=>steps.filter(step=>step===k).length
  const rounds=countSteps('repeat'),last=i===m.demo.length
  $('name').textContent='Фотоателье'
  Array.from(choices.children).forEach((el,j)=>el.setAttribute('aria-pressed',String(data[j]===d)))
  const status=last?(fixed?'✓ Заказ выполнен':'↻ Цикл без выхода'):i<2?'Источник временно недоступен':'Источник снова доступен'
  $('tag').textContent=status
  $('tag').className=last?(fixed?'success':'blocked'):''
  stats.textContent='Запросов к источнику: '+(countSteps('request')+countSteps('fresh'))+'   ·   Повторных чтений: '+countSteps('old')
  if(!fixed&&rounds){
    $('e_repeat').classList.add('returning')
    $('now').textContent='Круг '+rounds+' · '+m.states[d.frames[i]].actions[0]
    if(last){
      $('now').textContent='Три круга без нового запроса'
      $('detail').textContent='Показ остановлен. Ответ №1 пуст. Выберите «После исправления» и нажмите Play.'
    }
  }
}
compare()
