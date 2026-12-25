// Run with node --test tests/voice_ui.cjs. No microphone or browser required.
const {test}=require('node:test')
const assert=require('node:assert/strict')
const vm=require('node:vm')
const fs=require('node:fs')
const script=fs.readFileSync(__dirname+'/../index.html','utf8').split('<script>')[1].split('</script>')[0]
const flush=()=>new Promise(resolve=>setImmediate(resolve))
async function setup(){
 const calls=[], elements={},events={}, timers=[]
 let node,source
 function el(){
  return {lastChild:{},value:'',children:[],classList:{add(){},remove(){},toggle(){}},style:{},
   setAttribute(k,v){this[k]=v},getAttribute(k){return this[k]},querySelector:()=>el(),
   append(){},focus(){},click(){this.onclick()},replaceChildren(){}}
 }
 const get=id=>elements[id]??=el()
 get('input').form={requestSubmit(){this.onsubmit({preventDefault(){}})}}
 const track={enabled:true,stop(){this.stopped=true}}
 const env={
  document:{getElementById:get,createElement:el,body:el(),addEventListener(k,f){events[k]=f}},
  localStorage:{getItem(){},setItem(){}},window:{AudioContext:true,AudioWorkletNode:true,addEventListener(){}},
  navigator:{mediaDevices:{async getUserMedia(){return {getTracks:()=>[track]}}}},
  AudioContext:class{
   state='running';audioWorklet={addModule:async()=>{}}
   async resume(){}
   close(){this.state='closed'}
   createMediaStreamSource(){return {connect:()=>({connect(){}})}}
   async decodeAudioData(){return {}}
   createBufferSource(){return source={connect(){},start(){this.started=true},stop(){},disconnect(){}}}
  },
  AudioWorkletNode:class{constructor(){node=this;this.port={}} disconnect(){}},
  URL,Blob,AbortController,AbortSignal,clearTimeout,TextDecoderStream,Option:class{},setInterval(){},clearInterval(){},
  setTimeout(f){timers.push(f)},
  async fetch(path){
   calls.push(path)
   if(path==='/models')return Response.json({default:'q',models:['q']})
   if(path==='/voice/transcribe')return Response.json({text:'سلام'})
   if(path==='/chat/stream')return new Response('{"text":"سلام!"}\n{"done":true}\n')
   if(path==='/voice/speak')return new Response('wav')
   throw Error(path)
  }
 }
 vm.runInNewContext(script,env)
 await flush()
 return {get,track,calls,events,timers,env,source:()=>source,
  audio(count,level){for(let i=0;i<count;i++)node.port.onmessage({data:new Int16Array(128).fill(level)})}}
}
test('Talk sends after a pause, speaks once, listens again and releases the mic',async()=>{
 const app=await setup()
 app.get('talk').click();await flush()
 app.audio(50,1500);app.audio(160,0);await flush()
 assert.deepEqual(app.calls,['/models','/voice/transcribe','/chat/stream','/voice/speak'])
 assert.equal(app.track.enabled,false)
 assert.ok(app.source().started)
 app.source().onended();app.timers.shift()();await flush()
 assert.equal(app.track.enabled,true)
 app.get('talk').click()
 assert.ok(app.track.stopped)
})
test('Dictation waits for Send and plays with typed voice off',async()=>{
 const app=await setup()
 app.get('mic').click();await flush()
 app.audio(50,1000);app.get('mic').click();await flush()
 assert.equal(app.get('input').value,'سلام')
 assert.equal(app.calls.length,2)
 app.get('input').form.requestSubmit();await flush()
 assert.ok(app.source().started)
})
test('Silence ends the session without sending',async()=>{
 const app=await setup()
 app.get('talk').click();await flush()
 app.audio(1875,0)
 assert.ok(app.track.stopped)
 assert.deepEqual(app.calls,['/models'])
})
test('Leaving the tab stops recording',async()=>{
 const app=await setup()
 app.get('talk').click();await flush()
 app.env.document.hidden=true
 app.events.visibilitychange()
 assert.ok(app.track.stopped)
})
test('Hands-free waits through silence and interrupts speech for the next turn',async()=>{
 const app=await setup()
 app.get('hands').click();await flush()
 app.audio(4000,0)
 assert.deepEqual(app.calls,['/models'])
 assert.equal(app.track.enabled,true)
 app.audio(55,1550);app.audio(140,0);await flush()
 assert.deepEqual(app.calls,['/models','/voice/transcribe','/chat/stream','/voice/speak'])
 assert.equal(app.track.enabled,true)
 const first=app.source()
 assert.ok(first.started)
 app.get("barge").checked=true
 app.audio(50,1500)
 assert.equal(first.onended,null)
 app.audio(140,0);await flush()
 assert.notEqual(app.source(),first)
 assert.ok(app.source().started)
 app.source().onended();await flush()
 app.audio(3000,0)
 assert.equal(app.calls.length,7)
 app.get('hands').click()
 assert.ok(app.track.stopped)
})
test('Hands-free goodbye stops without sending to chat',async()=>{
 const app=await setup()
 app.env.fetch=async path=>{assert.equal(path,'/voice/transcribe');return Response.json({text:'خداحافظ.'})}
 app.get('hands').click();await flush()
 app.audio(55,1100);app.audio(140,0);await flush()
 assert.ok(app.track.stopped)
})
test('Hands-free plays the first sentence before the stream is complete',async()=>{
 const app=await setup()
 const original=app.env.fetch
 let writer
 const stream=new ReadableStream({start(c){writer=c}})
 app.env.fetch=async path=>path==='/chat/stream'?new Response(stream):original(path)
 app.get('hands').click();await flush()
 app.audio(50,1100);app.audio(140,0)
 const send=line=>writer.enqueue(new TextEncoder().encode(JSON.stringify(line)+'\n'))
 send({text:'سلام! '});await flush()
 const first=app.source()
 assert.ok(first.started)
 send({text:'خوبی؟'});send({done:true});writer.close();await flush()
 assert.equal(app.source(),first)
 first.onended();await flush()
 assert.notEqual(app.source(),first)
 app.env.document.hidden=true
 app.events.visibilitychange()
 assert.ok(app.track.stopped)
 assert.equal(app.source().onended,null)
})
test('Only cleaned text reaches chat, including on later turns',async()=>{
 const app=await setup()
 const originalFetch=app.env.fetch,requests=[]
 app.env.fetch=async(path,options)=>{
  if(path==='/voice/transcribe')return Response.json({text:'پایتخت آلمان کجاست؟',original:'پای تخد آلمان کجاد'})
  if(path==='/chat/stream')requests.push(JSON.parse(options.body))
  return originalFetch(path)
 }
 app.get('hands').click();await flush()
 app.audio(55,1200);app.audio(140,0);await flush()
 assert.equal(requests[0].text,'پایتخت آلمان کجاست؟')
 app.get('hands').click()
 const field=app.get('input')
 field.value='پای تخد آلمان کجاد';field.oninput();field.form.requestSubmit();await flush()
 assert.equal(requests[1].text,'پای تخد آلمان کجاد')
 assert.deepEqual(requests[1].history[0],{role:'user',content:'پایتخت آلمان کجاست؟'})
})
test('Hands-free survives 12 turns with speaker echo and short background clicks',async()=>{
 const app=await setup()
 app.get('hands').click();await flush()
 for(let n=0;n<12;n++){
  app.audio(100,0);app.audio(5,1200);app.audio(150,0)
  assert.equal(app.calls.length,1+n*3)
  app.audio(60,1250);app.audio(150,0);await flush()
  assert.equal(app.calls.length,4+n*3)
  const reply=app.source()
  assert.ok(reply.started)
  app.audio(300,2200);app.audio(175,0);await flush()
  assert.equal(app.source(),reply)
  assert.ok(reply.onended)
  reply.onended();await flush()
  assert.equal(app.get('voiceNotice').textContent,'Listening · Your turn')
 }
 app.get('hands').click()
 assert.ok(app.track.stopped)
})
test('Playback error recovers and Skip reply restores listening',async()=>{
 const app=await setup()
 const original=app.env.fetch
 app.env.fetch=async path=>path==='/voice/speak'?new Response('',{status:503}):original(path)
 app.get('hands').click();await flush()
 app.audio(55,1200);app.audio(150,0);await flush()
 assert.match(app.get('voiceNotice').textContent,/Listening again/)
 assert.ok(!app.track.stopped)
 app.env.fetch=original
 app.audio(55,1200);app.audio(150,0);await flush()
 assert.ok(app.source().started)
 app.get('skip').click();await flush()
 assert.equal(app.source().onended,null)
 assert.equal(app.get('voiceNotice').textContent,'Listening · Your turn')
})
test('Busy transcriber retries the same clip and gets a spoken response',async()=>{
 const app=await setup()
 const original=app.env.fetch
 let busy=true,clip
 app.env.fetch=async(path,options)=>{
  if(path==='/voice/transcribe'){
   if(busy){busy=false;clip=options.body;return new Response('',{status:429})}
   assert.equal(options.body,clip)
  }
  return original(path,options)
 }
 app.get('hands').click();await flush()
 app.audio(55,1200);app.audio(150,0);await flush()
 app.timers.shift()();await flush()
 assert.ok(app.source().started)
})
