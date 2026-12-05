/* Real browser: multi-commodity progress, forms, unloads, identity and disconnects. */
import {spawn} from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'elitelab-loading-browser-'));
const shots=path.join(root,'artifacts','loading');fs.mkdirSync(shots,{recursive:true});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const server=spawn(process.env.PYTHON||'python',['-u','tests/loading_server.py'],{cwd:root,windowsHide:true,env:{...process.env,ELITELAB_DATA_DIR:tmp,ELITELAB_SETTINGS:path.join(tmp,'settings.json'),ELITELAB_INSTANCE_DIR:path.join(tmp,'instance')}});
let output='',logs='',chrome,ws;
server.stdout.on('data',d=>output+=d);server.stderr.on('data',d=>logs+=d);
try{
  for(let i=0;i<100&&!output.includes('\n');i++){assert.equal(server.exitCode,null,logs);await sleep(100);}
  const port=Number(output.trim().split('\n')[0]);assert.ok(port,logs);
  const base=`http://127.0.0.1:${port}`;
  const profile=path.join(tmp,'chrome');
  chrome=spawn(process.env.CHROME_BIN||'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--remote-debugging-port=0',`--user-data-dir=${profile}`,'about:blank'],{windowsHide:true,stdio:'ignore'});
  const debug=path.join(profile,'DevToolsActivePort');
  for(let i=0;i<200&&!fs.existsSync(debug);i++)await sleep(100);
  assert.ok(fs.existsSync(debug),'Chrome did not start');
  const debugPort=Number(fs.readFileSync(debug,'utf8').split('\n')[0]);
  const pages=await(await fetch(`http://127.0.0.1:${debugPort}/json`)).json();
  ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  let sequence=0;const pending=new Map(),errors=[];
  ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p.reject(m.error):p.resolve(m.result);}else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails);};
  const send=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence,timer=setTimeout(()=>reject(Error('CDP timeout '+method)),12000);pending.set(id,{resolve:r=>{clearTimeout(timer);resolve(r);},reject:e=>{clearTimeout(timer);reject(e);}});ws.send(JSON.stringify({id,method,params}));});
  const ev=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
  const wait=async expression=>{for(let i=0;i<100;i++){if(await ev(expression))return;await sleep(100);}throw Error('Timed out: '+expression+'\n'+logs);};
  const click=sel=>ev(`document.querySelector(${JSON.stringify(sel)}).click();true`);
  const update=async state=>{const r=await fetch(base+'/test/state',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(state)});assert.ok(r.ok,await r.text());};
  const shot=async(name,width,height)=>{await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<500});await ev('scrollTo(0,0);true');await sleep(150);assert.ok(await ev('document.documentElement.scrollWidth')<=width,'Horizontal overflow '+name);const r=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});fs.writeFileSync(path.join(shots,name+'.png'),Buffer.from(r.data,'base64'));};
  await send('Runtime.enable');await send('Page.enable');await send('Network.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:1440,height:1080,deviceScaleFactor:1,mobile:false});
  await send('Page.navigate',{url:base+'/modules/loading/index.html'});
  await wait("document.querySelectorAll('.commodity').length===2");
  assert.equal(await ev("document.querySelector('#remaining').textContent"),'14,065');
  assert.ok(await ev("document.querySelector('.filled').getBoundingClientRect().width>100"));
  assert.match(await ev("document.querySelector('#next-title').textContent"),/Deliver 1,040 t of gold/);
  await shot('loading-desktop',1440,1080);await shot('loading-mobile',390,844);
  await update({party:{mode:'leader',local_id:'self',members:[{id:'friend',cmdr:'<img src=x onerror=alert(1)>',ship:'Type-9',capacity:790,last_seen:new Date().toISOString(),cargo:[{key:'gold',count:700}],system:'Sol',activity:'hauling'}]}});
  await wait("document.querySelectorAll('.friend').length===1");
  assert.equal(await ev("document.querySelectorAll('#friends-list img').length"),0);
  assert.match(await ev("document.querySelector('#friends-list').textContent"),/700 t gold/);
  await click('#edit');
  await ev("document.querySelector('.target-input').value='19000';true");await sleep(2400);
  assert.equal(await ev("document.querySelector('.target-input').value"),'19000');
  await click('button[type=submit]');await wait("!document.querySelector('#editor').open");
  await send('Page.reload');await wait("document.querySelector('#remaining').textContent==='13,065'");
  await click('#edit');await ev("document.querySelector('#edit-mode').value='unload';document.querySelectorAll('.target-input').forEach(e=>e.value=0);true");
  await click('button[type=submit]');await wait("document.querySelector('#mode').textContent==='UNLOADING MANIFEST'");
  await update({trade:{inventory:{gold:{stock:0,name:'Gold'},palladium:{stock:0,name:'Palladium'}}}});
  await wait("document.querySelector('#next-title').textContent==='Carrier target reached'");
  assert.match(await ev("document.querySelector('#next-copy').textContent"),/may still need selling/);
  await shot('unloading-desktop',1440,1080);
  await update({trade:{inventory:{gold:{stock:null,name:'<img src=x onerror=alert(1)>'},palladium:{stock:0,name:'Palladium'}}}});
  await wait("document.querySelector('#remaining').textContent==='--'");
  assert.equal(await ev("document.querySelectorAll('#goods img').length"),0);
  await click('#edit');await update({journal:{cmdr:'Other pilot'}});await sleep(2400);await click('button[type=submit]');
  await wait("document.querySelector('#form-error').textContent.includes('changed')");await click('#close-editor');
  await send('Network.emulateNetworkConditions',{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
  await wait("document.body.dataset.offline==='true'");
  assert.match(await ev("document.querySelector('#error').textContent"),/last received/);
  await send('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});
  await wait("document.body.dataset.offline==='false'");
  // Exercise the native card lifecycle and its isolated styles using the real module.
  await update({journal:{cmdr:'Test pilot'}});
  await ev(`document.body.innerHTML='<div id="embedded"></div>';window.Lab={card(def){window.loadingCard=def;def.mount(document.getElementById('embedded'));}};const script=document.createElement('script');script.src='/modules/loading/card.js';document.body.append(script);true`);
  await wait("document.getElementById('embedded').shadowRoot?.querySelectorAll('.commodity').length===2");
  await ev("document.getElementById('embedded').shadowRoot.getElementById('edit').click();true");
  assert.equal(await ev("document.getElementById('embedded').shadowRoot.getElementById('editor').open"),true);
  await ev("document.getElementById('embedded').shadowRoot.getElementById('editor').close();true");
  await shot('loading-embedded',1440,1080);
  await ev("loadingCard.unmount(document.getElementById('embedded'));true");
  if(process.env.ELITELAB_INTEGRATED){
    await send('Page.navigate',{url:process.env.ELITELAB_INTEGRATED});
    await wait("document.querySelector('#card-loading .body')?.shadowRoot?.querySelectorAll('.commodity').length===2");
    assert.ok(await ev("document.querySelector('#card-loading .body').shadowRoot.querySelector('.filled').getBoundingClientRect().width>100"));
    await shot('loading-integrated',1440,1080);
    await shot('loading-integrated-mobile',390,844);
  }
  if(process.env.ELITELAB_LIVE_PREVIEW){
    await send('Page.navigate',{url:process.env.ELITELAB_LIVE_PREVIEW});await wait("document.querySelectorAll('.commodity').length===2");
    await shot('loading-live-desktop',1440,1080);await shot('loading-live-mobile',390,844);
  }
  assert.deepEqual(errors,[]);console.log('PASS: live update, editor persistence, reload, unload, unknown stock, escaped text, owner guard, offline recovery, desktop and mobile.');
  console.log('Screenshots: '+shots);
}finally{ws?.close();chrome?.kill();server.kill();}
