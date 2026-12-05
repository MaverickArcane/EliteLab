(() => {
  const {esc,fmt}=Lab.util;
  const number=n=>n==null?'--':fmt(n);
  const date=value=>value&&Number.isFinite(Date.parse(value))?new Date(value).toLocaleString():'Not observed';
  const status=s=>({active:'Construction recorded',complete:'Complete',failed:'Failed',awaiting_confirmation:'Awaiting depot confirmation',unknown:'Requirements unknown'}[s]||s);
  Lab.card({id:'colonies',requires:['colonies'],mount(el){
    if(!document.getElementById('colonies-style')){
      const css=document.createElement('link');css.id='colonies-style';css.rel='stylesheet';css.href='/modules/colonies/style.css';document.head.append(css);
    }
    el.classList.add('colonies-view');
    el.innerHTML=`<div class="colony-heading"><div><div class="colony-eyebrow">COLONISATION / CONSTRUCTION</div><h1>Colony projects</h1><p>What the depot needs. What your next hold can deliver.</p></div><div class="colony-selectors"><label>Depot journals<select id="colony-observer" aria-label="Depot journal source"></select></label><label>Project<select id="colony-project" aria-label="Construction project"><option>Reading journals...</option></select></label></div></div>
      <p id="colony-error" role="alert" hidden></p><div id="colony-empty" hidden></div>
      <div id="colony-detail" hidden><div class="colony-title"><div><h2 id="colony-name"></h2><p id="colony-location"></p></div><span id="colony-status"></span></div>
      <div class="colony-metrics"><div><span>STILL NEEDED AT DEPOT</span><strong id="colony-needed">--</strong><small>tonnes to deliver</small></div><div><span>ABOARD / USEFUL HERE</span><strong id="colony-aboard">--</strong><small>in transit, not delivered</small></div><div><span>STILL TO COLLECT</span><strong id="colony-collect">--</strong><small>after your current cargo</small></div><div><span>TOTAL REQUIREMENT</span><strong id="colony-required">--</strong><small>tonnes across all commodities</small></div></div>
      <div class="colony-evidence"><span id="colony-observed"></span><span id="colony-local"></span><p>Depot totals include other commanders' deliveries only as of the last depot update. Later deliveries from these two journal sources are added once. Visit the depot to refresh shared totals.</p></div>
      <div class="colony-table-wrap"><table><thead><tr><th>Commodity</th><th>Required</th><th>Recorded delivered</th><th>Aboard</th><th>Still needed</th><th>To collect</th></tr></thead><tbody id="colony-resources"></tbody></table></div>
      <p class="colony-foot" id="colony-cargo-at"></p></div>`;
    const $=id=>el.querySelector('#'+id);
    let timer,disposed=false,request=0,owner,selected,observer,currentOwner;
    const key=()=>`colonies.project.${owner}`;
    function render(data){
      if(currentOwner!==undefined&&currentOwner!==data.current_owner){
        currentOwner=data.current_owner;observer=null;selected=null;owner=undefined;poll();return;
      }
      currentOwner=data.current_owner;
      const sources=data.profiles.map(p=>`<option value="${esc(p.owner)}" ${p.owner===data.owner?'selected':''}>${esc(p.cmdr)} (${p.project_count} projects)</option>`).join('');
      if($('colony-observer').dataset.options!==sources){$('colony-observer').innerHTML=sources;$('colony-observer').dataset.options=sources;}
      $('colony-observer').disabled=!data.profiles.length;

      if(owner!==data.owner){
        owner=data.owner;selected=null;
        try{selected=localStorage.getItem(key());}catch(_){}
        if(selected&&!data.projects.some(p=>String(p.market_id)===selected))selected=null;
        if(selected&&String(data.selected?.market_id)!==selected){poll();return;}
      }
      if(data.selection_missing){selected=null;poll();return;}
      const options=data.projects.map(p=>`<option value="${p.market_id}" ${p.market_id===data.selected?.market_id?'selected':''}>${esc(p.name)} / ${esc(p.system||'Unknown system')} / ${p.snapshot_at&&Date.now()-Date.parse(p.snapshot_at)>30*86400000?'Historical / ':''}${esc(status(p.status))}</option>`).join('');
      if($('colony-project').dataset.options!==options){$('colony-project').innerHTML=options;$('colony-project').dataset.options=options;}
      $('colony-project').disabled=!data.projects.length;
      $('colony-empty').hidden=!!data.selected;$('colony-detail').hidden=!data.selected;
      $('colony-empty').textContent=data.scanning?'Reading construction history...':'No construction depot recorded in this journal source yet. Visit a construction depot and open its requirements to populate this view.';
      $('colony-error').hidden=!data.error;$('colony-error').textContent=data.error||'';
      const p=data.selected;if(!p)return;
      $('colony-name').textContent=p.name;
      $('colony-location').textContent=`${p.system||'System not observed'} / Depot ${p.market_id} / Records: ${data.observer_name||'unknown'} / Hauling: ${data.cmdr||'unknown'}`;
      $('colony-status').textContent=status(p.status);$('colony-status').dataset.status=p.status;
      $('colony-needed').textContent=number(p.remaining);$('colony-aboard').textContent=number(p.aboard_useful);
      $('colony-collect').textContent=number(p.to_collect);$('colony-required').textContent=number(p.required);
      const historical=!!p.snapshot_at&&Date.now()-Date.parse(p.snapshot_at)>86400000;
      $('colony-observed').dataset.historical=String(historical);
      $('colony-observed').textContent=`${historical?'Historical depot update':'Last depot update'}: ${date(p.snapshot_at)} / ${p.snapshot_observer||data.observer_name}`;
      $('colony-local').textContent=p.local_since_snapshot?`Journal deliveries since then: ${number(p.local_since_snapshot)} t / ${date(p.last_delivery_at)}`:'';
      $('colony-resources').innerHTML=p.rows.map(r=>`<tr class="${r.remaining===0?'colony-supplied':''}"><th scope="row">${esc(r.name)}</th><td data-label="Required">${number(r.required)}</td><td data-label="Recorded delivered">${number(r.delivered)}${r.local?`<small>${number(r.confirmed)} depot + ${number(r.local)} later</small>`:''}</td><td data-label="Aboard">${number(r.aboard)}</td><td data-label="Still needed"><b>${number(r.remaining)}</b></td><td data-label="To collect">${number(r.to_collect)}</td></tr>`).join('')||'<tr><td colspan="6">Requirements not recorded.</td></tr>';
      $('colony-cargo-at').textContent=`Ship cargo observed: ${date(data.cargo_at)}. Cargo is shown against this project only; it is not reserved across projects.`;
    }
    async function poll(){
      clearTimeout(timer);const seq=++request;
      try{
        const query=new URLSearchParams();if(selected)query.set('market_id',selected);if(observer)query.set('observer',observer);
        const response=await fetch('/api/colonies?'+query,{cache:'no-store',signal:AbortSignal.timeout(7000)});
        if(!response.ok)throw Error(`EliteLab returned ${response.status}.`);
        const data=await response.json();if(disposed||seq!==request)return;render(data);
      }catch(e){if(!disposed&&seq===request){$('colony-error').hidden=false;$('colony-error').textContent='Disconnected. Showing last received figures. '+e.message;}}
      finally{if(!disposed&&seq===request)timer=setTimeout(poll,2000);}
    }
    $('colony-observer').onchange=()=>{observer=$('colony-observer').value;selected=null;poll();};
    $('colony-project').onchange=()=>{selected=$('colony-project').value;try{localStorage.setItem(key(),selected);}catch(_){}poll();};
    el._coloniesCleanup=()=>{disposed=true;++request;clearTimeout(timer);};poll();
  },render(){},unmount(el){el._coloniesCleanup?.();el.classList.remove('colonies-view');}});
})();
