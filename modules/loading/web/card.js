(() => {
  const {esc,fmt}=Lab.util;
  Lab.card({id:'loading',requires:['loading'],render(el,S){
    const b=S.loading||{};
    el.innerHTML=`<div class="big">${esc(b.carrier?.name||'Carrier loading')}</div><p>${b.manifest?`${esc(b.manifest.mode==='load'?'Loading':'Unloading')} &middot; ${fmt(b.remaining)} t remaining`:'Set a simple loading or unloading manifest.'}</p><p>${(b.rows||[]).map(r=>`${esc(r.name)}: ${fmt(r.stock)} / ${fmt(r.target)} t`).join(' &middot; ')}</p><a class="btn" href="/modules/loading/index.html">Open loading desk</a>`;
  }});
})();
