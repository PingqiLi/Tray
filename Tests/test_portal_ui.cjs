const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname,'../assets/personal/portal/app.js'),'utf8');
const ids = ['local.codex-pool','local.guitar-daily','local.shiguang','local.waylines','local.balance'];
const tick = () => new Promise(resolve=>setImmediate(resolve));
function element() {
  return {textContent:'',dataset:{},attributes:{},disabled:false,events:{},
    setAttribute(k,v){this.attributes[k]=v;},removeAttribute(k){delete this.attributes[k];},
    addEventListener(k,v){this.events[k]=v;}};
}
function fixture() {
  const cards = ids.map(id=>{
    const badge=element(),text=element();
    badge.dataset.state='checking';badge.querySelector=()=>text;
    return {dataset:{app:id},querySelector:()=>badge,text};
  });
  const elements=Object.fromEntries(['refresh','status-message','checked-at','announcement'].map(k=>[k,element()]));
  const document={hidden:false,events:{},querySelectorAll:()=>cards,getElementById:k=>elements[k],addEventListener(k,v){this.events[k]=v;}};
  const window={events:{},addEventListener(k,v){this.events[k]=v;}};
  const timers=new Map();let timer=0;
  const state={calls:0,reply:()=>Promise.resolve({ok:true,json:async()=>({apps:ids.map(id=>({id,state:'online'})),checkedAt:new Date().toISOString()})})};
  const context={document,window,AbortController,Date,Object,Error,
    fetch:(...args)=>{state.calls++;return state.reply(...args);},
    setTimeout:(fn,delay)=>{timers.set(++timer,{fn,delay});return timer;},clearTimeout:id=>timers.delete(id)};
  vm.runInNewContext(source,context);
  return {cards,elements,document,window,timers,state};
}
test('actual status labels, partial results, manual refresh and no overlapping polls',async()=>{
  const f=fixture();await tick();
  assert.equal(f.elements['status-message'].textContent,'5 个入口，5 个可访问');
  assert.deepEqual(f.cards.map(x=>x.text.textContent),['可访问','可访问','可访问','可访问','可访问']);
  let finish;
  f.state.reply=()=>new Promise(resolve=>{finish=resolve;});
  f.elements.refresh.events.click();f.elements.refresh.events.click();
  assert.equal(f.state.calls,2);assert.equal(f.elements.refresh.disabled,true);
  finish({ok:true,json:async()=>({apps:[{id:ids[0],state:'offline'},{id:ids[1],state:'error'},{id:ids[2],state:'restricted'}],checkedAt:new Date().toISOString()})});
  await tick();
  assert.deepEqual(f.cards.map(x=>x.text.textContent),['未连接','服务异常','需要授权','未确认','未确认']);
  assert.equal(f.elements.refresh.disabled,false);
  assert.equal([...f.timers.values()].filter(t=>t.delay===20000).length,1);
});
test('portal template cards match example config structure and icons',()=>{
  const html = fs.readFileSync(path.join(__dirname,'../assets/personal/portal/index.html'),'utf8');
  const example = JSON.parse(fs.readFileSync(path.join(__dirname,'../Config/portal.example.json'),'utf8'));
  const cards = [...html.matchAll(/<a\b[^>]*data-app="([^"]+)"[^>]*>[\s\S]*?<\/a>/g)];
  assert.deepEqual(cards.map(card=>card[1]), example.apps.map(app=>app.id));
  const first = cards[0][0];
  assert.match(first, /data-state="checking"/);
  assert.match(first, /<img src="\/icons\/codex-pool\.png" width="52" height="52" alt="">/);
  const icon = fs.readFileSync(path.join(__dirname,'../assets/app-icons/png/codex-pool-128.png'));
  assert.equal(icon.toString('ascii',1,4),'PNG');
  assert.equal(icon.readUInt32BE(16),128);
  assert.equal(icon.readUInt32BE(20),128);
});
test('failed or stale detection clears previous green indicators',async()=>{
  const f=fixture();await tick();
  for (const reply of [()=>Promise.reject(new Error('offline')),()=>Promise.resolve({ok:false}),
    ()=>Promise.resolve({ok:true,json:async()=>({apps:ids.map(id=>({id,state:'online'})),checkedAt:'2000-01-01T00:00:00Z'})})]) {
    f.state.reply=reply;f.elements.refresh.events.click();await tick();
    assert.ok(f.cards.every(x=>x.querySelector().dataset.state==='unknown'));
    assert.equal(f.elements['checked-at'].textContent,'');
    assert.equal(f.elements.refresh.disabled,false);
  }
});
test('hidden pages stop polling and resume with a fresh check',async()=>{
  const f=fixture();await tick();
  f.document.hidden=true;f.document.events.visibilitychange();
  assert.equal(f.timers.size,0);
  f.elements.refresh.events.click();assert.equal(f.state.calls,1);
  f.document.hidden=false;f.document.events.visibilitychange();await tick();
  assert.equal(f.state.calls,2);
});
