/* Synthetic local phone session, real authentication, SSE and journal watcher. */
import {spawn} from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import {randomBytes} from 'node:crypto';
import {waitForChromePage} from './chrome-ready.mjs';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const temporary=fs.mkdtempSync(path.join(os.tmpdir(),'elitelab-deck-browser-'));
const artifacts=path.join(root,'artifacts','steamdeck');
fs.mkdirSync(artifacts,{recursive:true});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const reservation=http.createServer();
await new Promise(r=>reservation.listen(0,'127.0.0.1',r));
const port=reservation.address().port;
await new Promise(r=>reservation.close(r));
const base=`http://127.0.0.1:${port}`, token=randomBytes(24).toString('base64url');
const journals=path.join(temporary,'journals');
fs.mkdirSync(journals);
const journal=path.join(journals,'Journal.fixture.log');
fs.copyFileSync(path.join(root,'tests/fixtures/journals/Journal.2026-10-22T100000.01.log'),journal);
const settings=path.join(temporary,'settings.json');
fs.writeFileSync(settings,JSON.stringify({host:'127.0.0.1',port,journal_dir:journals,data_dir:path.join(temporary,'data')}));
const env={...process.env,ELITELAB_SETTINGS:settings,ELITELAB_AUTH_TOKEN:token,ELITELAB_OFFLINE:'1',
  ELITELAB_JOURNAL_DIR:journals,ELITELAB_HOST:'127.0.0.1',ELITELAB_PORT:String(port),
  ELITELAB_DATA_DIR:path.join(temporary,'data'),ELITELAB_INSTANCE_DIR:path.join(temporary,'instance')};
let server,chrome,ws,log='',send,evaluate;
function launch(){
  server=spawn(process.env.PYTHON||'python3',['-m','elitelab','serve','--no-browser'],{cwd:root,env});
  server.stderr.on('data',d=>log+=d);server.stdout.on('data',d=>log+=d);
}
async function until(fn,message,timeout=20000){
  const end=Date.now()+timeout;
  while(Date.now()<end){if(await fn())return;await sleep(100);}
  throw Error(message);
}
async function shot(name){
  // A visible label travels with the image; it is not a Steam Deck hardware result.
  await evaluate(`(()=>{let e=document.getElementById('fixture-evidence');if(!e){e=document.createElement('div');e.id='fixture-evidence';document.body.prepend(e);}e.textContent='LOCAL BROWSER TEST | SYNTHETIC JOURNALS | NOT STEAM DECK HARDWARE';e.style.cssText='padding:8px;background:#413018;color:#fff;font:12px monospace;text-align:center';})()`);
  const image=await send('Page.captureScreenshot',{format:'png'});
  fs.writeFileSync(path.join(artifacts,name+'.png'),Buffer.from(image.data,'base64'));
}
try{
  launch();
  await until(async()=>{try{return (await fetch(base+'/api/health',{headers:{Authorization:'Bearer '+token}})).ok;}catch{return false;}},'Server did not start');
  assert.equal((await fetch(base+'/api/state')).status,401);
  const profile=path.join(temporary,'chrome');
  chrome=spawn(process.env.CHROME_BIN||'google-chrome',['--headless=new','--no-sandbox','--disable-gpu',
    '--no-first-run','--no-default-browser-check','--remote-debugging-port=0',`--user-data-dir=${profile}`,'about:blank'],{stdio:'ignore'});
  const page=await waitForChromePage(chrome,path.join(profile,'DevToolsActivePort'));
  ws=new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  let sequence=0;const pending=new Map();
  ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p.reject(m.error):p.resolve(m.result);}};
  send=(method,params={})=>new Promise((resolve,reject)=>{
    const id=++sequence,timer=setTimeout(()=>reject(Error('CDP timeout '+method)),10000);
    pending.set(id,{resolve:r=>{clearTimeout(timer);resolve(r);},reject:e=>{clearTimeout(timer);reject(e);}});
    ws.send(JSON.stringify({id,method,params}));
  });
  evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await send('Page.navigate',{url:base});
  await until(()=>evaluate("!!document.querySelector('#login-form')"),'Phone sign-in missing');
  await shot('phone-login');
  await evaluate(`document.querySelector('#login-form [name=token]').value='wrong';document.querySelector('#login-form').requestSubmit();true`);
  await until(()=>evaluate("document.querySelector('#login-error')?.textContent.includes('invalid')"),'Wrong token was not rejected');
  await evaluate(`document.querySelector('#login-form [name=token]').value=${JSON.stringify(token)};document.querySelector('#login-form').requestSubmit();true`);
  await until(()=>evaluate("document.querySelector('#h-live')?.classList.contains('live') && !!document.querySelector('#grid .card')"),'Authenticated dashboard missing');
  assert.equal(await evaluate('document.cookie.includes("elitelab_session")'),false,'Session must be HttpOnly');
  assert.equal(await evaluate('location.href.includes("token")'),false);
  fs.appendFileSync(journal,'\n'+JSON.stringify({timestamp:'2026-12-02T22:00:00Z',event:'FSDJump',StarSystem:'Deck Fixture Arrival',StarPos:[1,2,3],JumpDist:4})+'\n');
  await until(()=>evaluate('Lab.state.journal.system === "Deck Fixture Arrival"'),'Live journal was not received');
  await shot('phone-live');
  // Confirm real heartbeat traffic, then suspend only this fixture process to
  // simulate a silent link: TCP remains open and EventSource need not emit error.
  await evaluate('window.fixtureHeartbeats=0;Lab.events.addEventListener("heartbeat",()=>window.fixtureHeartbeats++);true');
  await until(()=>evaluate('window.fixtureHeartbeats > 0'),'Heartbeat missing',20000);
  if(process.platform!=='win32'){
    server.kill('SIGSTOP');
    await until(()=>evaluate('document.querySelector("#h-live").textContent.includes("stale")'),'Silent outage remained live',55000);
    await shot('phone-stale');
    server.kill('SIGCONT');
    await until(()=>evaluate('document.querySelector("#h-live").classList.contains("live")'),'Resume did not recover');
  }
  server.kill('SIGTERM');
  await until(()=>server.exitCode!==null||server.signalCode!==null,'Fixture did not stop');
  await until(()=>evaluate('!document.querySelector("#h-live").classList.contains("live")'),'Disconnect remained live');
  launch();
  await until(()=>evaluate('document.querySelector("#h-live").classList.contains("live")'),'Restart did not reconnect');
  // Expire the browser session while SSE is interrupted, then verify re-login.
  await send('Network.clearBrowserCookies');
  await evaluate('Lab.events.onerror();true');
  await until(()=>evaluate('!!document.querySelector("#login-form")'),'Expired session did not offer login');
  await evaluate(`document.querySelector('#login-form [name=token]').value=${JSON.stringify(token)};document.querySelector('#login-form').requestSubmit();true`);
  await until(()=>evaluate('document.querySelector("#h-live").classList.contains("live")'),'Re-login did not recover');
  await send('Emulation.setDeviceMetricsOverride',{width:1280,height:800,deviceScaleFactor:1,mobile:false});
  await shot('desktop-recovered');
  console.log('PASS: phone login/rejection, HttpOnly session, live synthetic journal, real heartbeat, silent outage, resume, server restart and session re-login.');
}finally{
  if(server?.exitCode===null){server.kill('SIGCONT');server.kill('SIGTERM');}
  ws?.close();chrome?.kill();
  fs.writeFileSync(path.join(artifacts,'browser-server.log'),log.split(token).join('[REDACTED]'));
}
