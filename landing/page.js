const $ = s => document.querySelector(s)
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
$('.theme').onclick = () => document.documentElement.classList.toggle('dark')
const networks = [['ig','Instagram'],['tt','TikTok'],['yt','YouTube']]
for (const wave of document.querySelectorAll('.wave')) {
  for(let i=0;i<42;i++){
    const bar = document.createElement('i')
    bar.style.height = 15+Math.abs(Math.cos(i*13)*Math.sin(i*.23))*85+'%'
    wave.append(bar)
  }
}
const cameras = [...document.querySelectorAll('[data-cam]')]
const screenBox = $('.screen')
let active = 0, player
function selectCamera(index){
  active=index
  cameras.forEach((cam,i)=>cam.setAttribute('aria-pressed',i===active))
  screenBox.style.backgroundImage='url('+cameras[index].querySelector('img').src+')'

  $('.screen small').textContent='●  CAM 0'+(index+1)
}
function stop(){
  clearInterval(player)
  player=null
  $('.play').textContent='▶ Pornește montajul'
}
cameras.forEach((cam,i)=>cam.onclick=()=>{stop();selectCamera(i)})
selectCamera(0)
$('.play').onclick=()=>{
  if(player) return stop()
  const next=()=>selectCamera((active+1)%4)
  next()
  player=setInterval(next,1800)
  $('.play').textContent='Ⅱ  Pauză'
}
const demo = $('#demo')
new IntersectionObserver(([entry])=>{if(!entry.isIntersecting)stop()}).observe(demo)
const modal=$('#gallery')
for (const card of document.querySelectorAll('.grid button')) {
  card.onclick=()=>{
    const img=card.querySelector('img')
    $('#gallery img').src=img.src
    $('#gallery img').alt=img.alt
    modal.showModal()
  }
}
modal.onclick=e=>{if(e.target.tagName!=='IMG') modal.close()}
const canvas=$('canvas')
const ctx=canvas.getContext('2d')
const wordmark=canvas.getAttribute('aria-label')
const font='42px monospace'
ctx.font=font
canvas.width=Math.ceil(ctx.measureText(wordmark).width)
canvas.height=36
ctx.font=font
ctx.fillStyle='#1b1916'
ctx.fillText(wordmark,0,32)
