export function mountDesk(root=document){
const $=id=>root.querySelector('#'+id);
const surface=root===document?document.body:root;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=n=>n==null?'--':Number(n).toLocaleString();
const time=s=>s&&Number.isFinite(Date.parse(s))?new Date(s).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'--';
let board,editing,timer,request=0,disposed=false;
function nextMove(b){
  if(!b.ready)return ['Carrier not identified','Open your carrier management screen in game to refresh its identity.'];
  if(b.game_running===false)return ['Session ended','Your manifest is saved. Load into the game to continue this operation.'];
  if(!b.manifest)return ['Make a manifest','Choose load or unload, then add your commodity targets.'];
  if(b.target_reached)return ['Carrier target reached',b.manifest.mode==='unload'?'The planned stock has left the carrier. Cargo aboard your ship may still need selling.':'Your recorded carrier stock meets this manifest.'];
  const unknown=b.rows.find(r=>r.remaining==null);
  if(unknown)return ['Check carrier stock',`${unknown.name} has no recorded stock count. Verify it in the main carrier dashboard before using a remaining-trip estimate.`];
  const onShip=b.rows.find(r=>r.aboard>0&&(r.remaining>0||b.manifest.mode==='unload'));
  if(b.manifest.mode==='load'&&onShip)return [`Deliver ${fmt(Math.min(onShip.aboard,onShip.remaining))} t of ${onShip.name.toLowerCase()}`,`Your ${b.ship.name||'ship'} is carrying this cargo. Transfer it to the carrier to advance the manifest.`];
  if(b.manifest.mode==='unload'&&onShip)return [`Offload your ${onShip.name.toLowerCase()}`,`There are ${fmt(onShip.aboard)} t aboard your ship. A carrier withdrawal is not a confirmed sale.`];
  const row=b.rows.find(r=>r.remaining>0);
  if(!b.ship.capacity)return ['Ship capacity unknown','Load into your ship to get a next-load estimate.'];
  if(b.ship.cargo==null)return ['Refresh your ship cargo','The carrier target is known, but the available ship hold is not.'];
  const qty=Math.min(row.remaining,Math.max(0,b.ship.capacity-b.ship.cargo));
  if(!qty)return ['Your ship hold is full','Deliver or clear your existing cargo before collecting the next load.'];
  return [`${b.manifest.mode==='load'?'Collect':'Withdraw'} ${fmt(qty)} t of ${row.name.toLowerCase()}`,b.manifest.mode==='load'?'Suggested next load, limited by your free ship hold and the remaining target.':'Withdraw this amount from the carrier. Sell or deliver it at your chosen destination.'];
}
function render(b){
  board=b;
  if(b.dashboard_url&&/^http:\/\/(127\.0\.0\.1|localhost):\d+\/?$/.test(b.dashboard_url))root.querySelectorAll('a[href="/"]').forEach(a=>a.href=b.dashboard_url);
  const loading=b.manifest?.mode!=='unload';
  $('identity').textContent=`${b.carrier?.callsign||'FLEET CARRIER'} / ${b.cmdr||'COMMANDER UNKNOWN'}`;
  $('carrier-name').textContent=b.carrier?.name||'Your next full hold.';
  $('location').textContent=b.carrier?.system||'Carrier location not recorded';
  $('mode').textContent=loading?'LOADING MANIFEST':'UNLOADING MANIFEST';
  $('remaining').textContent=fmt(b.remaining);
  $('total-caption').textContent=b.manifest?`${fmt(b.rows.reduce((n,r)=>n+r.target,0))} t desired on carrier across ${b.rows.length} commodit${b.rows.length===1?'y':'ies'}`:'Set your first load or unload target.';
  $('aboard').innerHTML=`${fmt(b.aboard)} <small>t</small>`;
  $('ship-name').textContent=b.ship?.name||'Ship not recorded';
  $('runs').textContent=fmt(b.runs_to_collect);
  $('capacity').textContent=b.ship?.capacity?`${fmt(b.ship.capacity)} t hold${loading?' / current shipment already accounted for':''}`:'Ship capacity not recorded';
  $('manifest-caption').textContent=loading?'Stock on carrier / target':'Stock to leave on carrier';
  $('edit').disabled=!b.ready;
  $('goods').innerHTML=b.rows.length?b.rows.map((r,i)=>{
    const pct=r.progress==null?0:Math.max(0,Math.min(1,r.progress))*100;
    const transit=loading&&r.target&&r.stock!=null?Math.max(0,Math.min(100-pct,(r.aboard||0)/r.target*100)):0;
    const symbol={gold:'Au',palladium:'Pd',silver:'Ag',platinum:'Pt',tritium:'T'}[r.key]||String(i+1).padStart(2,'0');
    return `<article class="commodity" data-commodity="${esc(r.key)}"><div class="commodity-head"><div class="commodity-title"><span class="symbol">${symbol}</span><h3>${esc(r.name)}</h3></div><span class="badge">${r.remaining===0?'TARGET REACHED':r.stock==null?'STOCK UNKNOWN':loading?'LOADING':'UNLOADING'}</span></div><div class="commodity-value"><strong>${fmt(r.stock)}</strong><span>/ ${fmt(r.target)} t ${loading?'target':'to leave'}</span></div><div class="bar" role="progressbar" aria-label="${esc(r.name)} ${loading?'loaded':'removed from carrier'}" aria-valuemin="0" aria-valuemax="100" ${r.progress==null?'aria-valuetext="Stock unknown"':`aria-valuenow="${Math.round(pct)}"`}><div class="filled" data-width="${pct}"></div><div class="transit" data-width="${transit}"></div></div><div class="commodity-details"><span><b>${fmt(r.remaining)} t</b> ${loading?'still to load':'still to remove'}</span><span><b>${fmt(r.aboard)} t</b> aboard ship${transit?' / hatched':''}</span></div><div class="commodity-age">STOCK OBSERVED ${time(r.at)} &middot; ${esc(r.source||'No stock evidence')}</div></article>`;
  }).join(''):'<div class="empty">A simple plan for your next full hold.<br>Choose Edit manifest to get started.</div>';
  $('goods').querySelectorAll('[data-width]').forEach(el=>{el.style.width=el.dataset.width+'%';});
  const next=nextMove(b);$('next-title').textContent=next[0];$('next-copy').textContent=next[1];
  $('ship-location').textContent=b.ship?.station||b.ship?.system||'Unknown';
  $('route-carrier').textContent=[b.carrier?.name,b.carrier?.callsign].filter(Boolean).join(' / ')||'Unknown';
  $('activity').innerHTML=(b.feed||[]).map(e=>`<li><time>${time(e.ts)}</time><span>${esc(e.text||e.event)}</span></li>`).join('')||'<li>No recent journal activity.</li>';
  const friends=b.friends?.rows||[];
  $('friends-status').textContent=b.friends?.active?`${friends.filter(f=>!f.stale).length} reporting`:'Solo';
  $('friends-list').innerHTML=friends.length?friends.map(f=>`<article class="friend ${f.stale?'stale':''}"><div><strong>${esc(f.cmdr||'Commander')}</strong><small>${esc(f.ship||'Ship unknown')} / ${fmt(f.capacity)} t hold</small></div><div>${f.goods.map(g=>`${fmt(g.count)} t ${esc(g.name)}`).join(' / ')||'No manifest cargo reported'}<small>${f.credited?`${fmt(f.credited.tonnes)} t ${esc(f.credited.commodity)} credited to current trade job`:'No acknowledged delivery for this job'}</small></div><div>${esc(f.station||f.system||'Location unknown')}<small>${f.stale?'Stale / last seen '+time(f.last_seen):esc(f.activity||'Connected')}</small></div></article>`).join(''):'<div class="empty">Invite friends or join a crew using Party controls to see their live cargo and location here.</div>';
  const at=b.journal_at&&Date.parse(b.journal_at),age=at?Math.max(0,Math.floor((Date.now()-at)/1000)):null;
  $('journal-age').textContent=`Last game event ${time(b.journal_at)}${age!=null?` / ${age<60?age+'s':Math.floor(age/60)+'m'} ago`:''}${b.game_running===false?' / game session ended':''}`;
}
async function poll(){
  const seq=++request;
  try{
    const response=await fetch('/api/carrier-loading',{cache:'no-store',signal:AbortSignal.timeout(7000)});
    if(!response.ok)throw Error(response.status===401?'Sign in through the main dashboard, then return here.':`EliteLab returned ${response.status}.`);
    const b=await response.json();if(seq!==request||disposed)return;
    render(b);surface.dataset.offline='false';$('connection').textContent='Connected';$('error').hidden=true;
  }catch(e){
    if(disposed)return;
    surface.dataset.offline='true';$('connection').textContent='Disconnected';$('error').textContent=`Connection interrupted. Showing the last received numbers. ${e.message}`;$('error').hidden=false;
  }finally{if(!disposed)timer=setTimeout(poll,2000);}
}
function row(name='',target=0){
  const div=document.createElement('div');div.className='edit-row';
  div.innerHTML=`<label>Commodity<input class="commodity-input" required maxlength="80" placeholder="Gold" value="${esc(name)}"></label><label>Target tonnes<input class="target-input" type="number" min="0" max="25000" step="1" required value="${target}"></label><button type="button" aria-label="Remove commodity">&times;</button>`;
  div.querySelector('button').onclick=()=>div.remove();$('edit-rows').append(div);
}
$('edit').onclick=()=>{
  editing={owner:board.owner,revision:board.manifest?.revision||0};$('edit-mode').value=board.manifest?.mode||'load';$('edit-rows').replaceChildren();
  const entries=Object.entries(board.manifest?.targets||{});
  if(entries.length)entries.forEach(([k,v])=>row(k,v));else row();
  $('form-error').textContent='';$('editor').showModal();
};
$('close-editor').onclick=()=>$('editor').close();$('add-row').onclick=()=>{if($('edit-rows').children.length<16)row();};
$('manifest-form').onsubmit=async event=>{
  event.preventDefault();const targets={};
  for(const el of $('edit-rows').children){const name=el.querySelector('.commodity-input').value.trim().toLowerCase();if(Object.hasOwn(targets,name)){$('form-error').textContent='Use one row per commodity.';return;}targets[name]=Number(el.querySelector('.target-input').value);}
  const button=event.submitter;button.disabled=true;
  try{
    const response=await fetch('/api/carrier-loading',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...editing,mode:$('edit-mode').value,targets}),signal:AbortSignal.timeout(7000)});
    const value=await response.json();if(!response.ok)throw Error(value.error||'Could not save manifest.');
    ++request;render(value);$('editor').close();
  }catch(e){$('form-error').textContent=e.message+' Refresh the manifest before retrying if the save outcome is uncertain.';}finally{button.disabled=false;}
};
if($('fullscreen'))$('fullscreen').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await (root.host||document.documentElement).requestFullscreen();}catch(_){$('fullscreen').textContent='Use browser full screen';}};
const hide=()=>{clearTimeout(timer);++request;};
const show=event=>{if(event.persisted&&!disposed){clearTimeout(timer);poll();}};
window.addEventListener('pagehide',hide);window.addEventListener('pageshow',show);poll();
return ()=>{disposed=true;hide();window.removeEventListener('pagehide',hide);window.removeEventListener('pageshow',show);};

}
if(document.getElementById("manifest-form"))mountDesk();
