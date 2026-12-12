const all = selector => [...document.querySelectorAll(selector)]
const clamp = x => Math.max(0, Math.min(1, x))
const range = (n, start, end) => clamp((n - start) / (end - start))
const wait = ms => new Promise(resolve => setTimeout(resolve, ms))
const root = document.documentElement
const wide = matchMedia('(min-width:801px) and (min-height:691px)')
const tiles = all('.tile')
const pairs = [['f','j'], ['g','b'], ['c','h']]
const startBox = $('#start')
let manualCamera = false
cameras.forEach((cam,index) => {
  const button = document.createElement('button')
  button.textContent = cam.textContent
  button.onclick = () => {
    startBox.close()
    stop()
    manualCamera = true
    selectCamera(index)
    demo.scrollIntoView()
    cameras[index].focus({preventScroll:true})
  }
  $('.choices').append(button)
})
$('.controls').addEventListener('click',()=>manualCamera=true)
startBox.onclick = event => {
  if(event.target === startBox || event.target.matches('[aria-label="Închide"]')) startBox.close()
}
$('.actions .pill').onclick = event => {
  if(event.ctrlKey || event.metaKey || event.shiftKey) return
  event.preventDefault()
  startBox.showModal()
}

function focusPair(index){
  const mobile = innerWidth <= innerHeight
  const pair = mobile ? pairs[0] : pairs[index]
  tiles.forEach(tile => tile.classList.toggle('sharp',pair.some(key=>tile.classList.contains(key))))
  const [icon, name] = networks[mobile ? index : 0]
  $('.j use').setAttribute('href','#'+icon)
  $('.f small use').setAttribute('href','#'+icon)
  $('.f small').lastChild.textContent=' '+name
  const wave = $('.'+pair[0]+' .wave')
  if(wave && !reduced && !wave.dataset.drawn) [...wave.children].forEach((bar,i)=>{
    wave.dataset.drawn='true'
    bar.animate([{scale:'1 .2'},{scale:'1 1'}],{duration:240,delay:480+i*20,fill:'backwards'})
  })
}
let network=0
function write(text){
  const word = $('.word')
  word.textContent=text
  $('.type').style.translate=(-word.getBoundingClientRect().width/2)+'px 0'
}
function swapLogo(id){
  const old=$('.logos svg')
  const logo=old.cloneNode(true)
  logo.querySelector('use').setAttribute('href','#'+id)
  $('.logos').append(logo)
  old.animate([{}, {opacity:0,scale:.8,filter:'blur(4px)'}],160).finished.then(()=>old.remove())
  logo.animate([{scale:.55,opacity:0},{scale:1,opacity:1}],{duration:360,easing:'cubic-bezier(.23,1,.32,1)'})
}
async function typeLoop(){
  const word=$('.word')
  await wait(4900)
  while(true){
    if(document.hidden || scrollY >= innerHeight || startBox.open){
      await wait(450)
      continue
    }
    word.className='word typing'
    await wait(220)
    const previous=word.textContent
    for(let i=previous.length-1;i>=0;i--){
      write(previous.slice(0,i))
      await wait(i===previous.length-1?120:30)
    }
    await wait(170)
    network=(network+1)%networks.length
    const [icon,name]=networks[network]
    swapLogo(icon)
    focusPair(network)
    for(const letter of name+'.'){
      write(word.textContent+letter)
      await wait(46+Math.random()*30+(/[A-Z]/.test(name[word.textContent.length]||'')?34:0))
    }
    word.className='word tail'
    await wait(3260)
  }
}

function motion(){
  const hero=$('.hero'), story=$('.story'), steps=$('.steps'), grid=$('.grid')
  const layers=tiles.map((el,i)=>{
    el.style.setProperty('--period',(6.5+i*1.79%4)+'s')
    el.style.setProperty('--phase',-(i*2.17%8)+'s')
    el.style.setProperty('--bob',(4+i*1.8%5)+'px')
    el.style.setProperty('--delay',(80+i*153%520)+'ms')
    return {el,depth:.3+i*.16%.54}
  })
  let x=0,y=0,tx=0,ty=0,scroll=0,last=0,frame=0,lastCam=-1
  function measure(){
    for(const layer of layers){
      const el=layer.el
      layer.x=(el.offsetLeft+el.offsetWidth/2)/hero.clientWidth
      layer.bottom=el.offsetTop+el.offsetHeight
    }
    write($('.word').textContent)
    focusPair(network)
    request()
  }
  function request(){
    if(!frame) frame=requestAnimationFrame(render)
  }
  function render(now){
    frame=0
    const dt=Math.min(.05,(now-last)/1000)
    last=now
    const ease=(a,b,speed)=>a+(b-a)*(1-Math.exp(-dt*speed))
    const h=innerHeight, w=innerWidth
    const top=scrollY/h
    scroll=ease(scroll,clamp(top/1.5),7)
    x=ease(x,tx,5)
    y=ease(y,ty,5)
    let moving=Math.abs(x-tx)+Math.abs(y-ty)+Math.abs(scroll-clamp(top/1.5))>.0008
    if(top<1.2){
      $('h1').style.opacity=1-range(top,.04,.34)
      $('.actions').style.opacity=1-range(top,.19,.43)
      for(const layer of layers){
        const {el,bottom}=layer
        const target=el.classList.contains('sharp')?1.2:layer.depth
        layer.z=ease(layer.z??target,target,2.6)
        moving ||= Math.abs(layer.z-target)>.002
        const distance=layer.x*2-1
        const drift=Math.sign(distance)*(.04+.1*Math.abs(distance))*w*range(scroll,.08,.9)**2
        const scale=Math.min(1,w/1440)
        const dx=drift-26*scale*x*layer.z
        const dy=scroll*h*1.5*(.55-.3*layer.z)-16*scale*y*layer.z
        el.style.transform='translate3d('+dx+'px,'+dy+'px,0)'
        el.style.opacity=1-Math.max(range(bottom+dy,h*.85,h*.99)*range(top,0,.09),range(scroll,.45,.85))
      }
      if(moving) request()
    }
    root.style.setProperty('--wash',100*range(top,.22,.85)+'%')
    const bounds=demo.getBoundingClientRect()
    const progress=range(-bounds.top,0,bounds.height-h)
    if(bounds.bottom>0 && bounds.top<h){
      const t=wide.matches?progress:0
      const change=range(t,.43,.63)
      $('#demo em').style.opacity=Math.abs(change*2-1)
      $('#demo em').style.translate='0 '+((change<.5?-change:1-change)*.6)+'em'
      const index=Math.min(3,Math.floor(t*4))
      if(index!==lastCam){
        if(!player && !manualCamera)selectCamera(index)
        lastCam=index
      }
      const title=change<.5?'Ce cadru alegi?':'Greffier taie pe ritm.'
      if($('#demo em').textContent!==title)$('#demo em').textContent=title
      $('.sequence').style.setProperty('--played',(t*100)+'%')
    }
    const box=grid.getBoundingClientRect()
    if(box.top<h && box.bottom>0){
      for(const card of grid.children){
        const progress=range(h-card.getBoundingClientRect().top,0,h*.65)
        card.style.setProperty('--reveal',progress)
      }
    }
    if(!wide.matches){
      for(const step of steps.children)step.style.removeProperty('opacity')
    }else{
      const bounds=story.getBoundingClientRect()
      const progress=range(-bounds.top,0,bounds.height-h)
      story.style.setProperty('--move',progress)
      story.style.setProperty('--tint',100*Math.sin(progress*Math.PI)+'%')
      for(const [i,step] of [...steps.children].entries()){
        const delta=Math.abs(i-2*progress)
        step.style.opacity=1-.68*clamp(delta)
        step.classList.toggle('reading',delta<.5)
      }
    }
  }
  addEventListener('pointermove',event=>{
    if(event.pointerType==='touch'||scrollY>innerHeight)return
    tx=event.clientX/innerWidth*2-1
    ty=event.clientY/innerHeight*2-1
    request()
  },{passive:true})
  root.addEventListener('pointerleave',()=>{tx=ty=0;request()})
  addEventListener('resize',measure)
  addEventListener('scroll',request,{passive:true})
  document.fonts.ready.then(measure)
  root.classList.add('motion')
  measure()
  const reveal = new IntersectionObserver(entries=>{
    for(const entry of entries){
      if(!entry.isIntersecting) continue
      const el=entry.target
      if(el===canvas){
        const original=ctx.getImageData(0,0,canvas.width,canvas.height)
        const dots=[]
        for(let i=0;i<original.data.length;i+=4){
          if(original.data[i+3])dots.push([i,original.data[i+3],Math.random()*.42+i/4%canvas.width/canvas.width*.37])
        }
        const start=performance.now()
        function draw(now){
          const elapsed=(now-start)/1200
          for(const [offset,alpha,delay] of dots) original.data[offset+3]=alpha*clamp((elapsed-delay)*5)
          ctx.putImageData(original,0,0)
          if(elapsed<1) requestAnimationFrame(draw)
        }
        requestAnimationFrame(draw)
      }else{
        el.animate([{opacity:0,translate:'0 18px'}, {opacity:1,translate:'0 0'}],{
          duration:540, delay:el.matches('details')?[...el.parentElement.children].indexOf(el)*64:0,
          easing:'cubic-bezier(.23,1,.32,1)',fill:'backwards'
        })
      }
      reveal.unobserve(el)
    }
  },{threshold:.12})
  all('details,.closing h2,footer canvas').forEach(el=>reveal.observe(el))
  typeLoop()
}
if(!reduced)motion()
