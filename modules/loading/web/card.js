import {mountDesk} from './desk.js';

const template=`
<div id="error" role="alert" hidden></div>
<div class="heading"><div><div class="eyebrow" id="identity">FLEET CARRIER OPERATIONS</div><h1 id="carrier-name">Your next full hold.</h1><p id="location">Connecting to your carrier journal.</p></div><div class="desk-actions"><span id="connection" role="status">Connecting</span><button id="edit" class="primary" disabled>Edit manifest</button></div></div>
<div class="overview"><div class="overview-main"><span class="eyebrow" id="mode">LOADING MANIFEST</span><div class="total"><span id="remaining">--</span><span class="unit">t to go</span></div><p id="total-caption">Carrier stock and ship cargo, kept separate.</p></div><div class="overview-stat"><span class="eyebrow">ABOARD YOUR SHIP</span><strong id="aboard">-- <small>t</small></strong><span id="ship-name">Waiting for ship</span></div><div class="overview-stat"><span class="eyebrow">COLLECTION TRIPS LEFT</span><strong id="runs">--</strong><span id="capacity">Based on your current cargo capacity</span></div></div>
<div class="desk-grid"><section><div class="section-heading"><h2>Manifest</h2><span id="manifest-caption">Desired stock aboard the carrier</span></div><div id="goods" class="goods"><div class="empty">Your manifest will appear here.</div></div><div class="evidence">Progress follows recorded carrier stock. Cargo on your ship is shown separately. Targets do not reserve carrier space.</div></section>
<aside><div class="next"><span class="eyebrow">NEXT MOVE</span><h2 id="next-title">Waiting for the journal</h2><p id="next-copy">Your next delivery will appear here.</p><div class="route"><div><span class="route-dot"></span><div><small>YOUR LOCATION</small><strong id="ship-location">--</strong></div></div><div><span class="route-dot destination"></span><div><small>CARRIER</small><strong id="route-carrier">--</strong></div></div></div></div></aside></div>
<section class="friends"><div class="section-heading"><h2>Friends <small id="friends-status">Solo</small></h2><a href="/?workspace=carrier">Party controls &nearr;</a></div><div id="friends-list"></div><p class="evidence">Shared cargo is in transit. Only acknowledged deliveries appear as credited; neither changes your recorded carrier stock.</p></section>
<details class="activity"><summary>Recent activity</summary><ol id="activity"></ol></details><div class="desk-footer"><span id="journal-age">Waiting for a journal update</span><span>Local journal data &middot; refreshes every 2 seconds</span></div>
<dialog id="editor"><form id="manifest-form"><div class="dialog-heading"><div><span class="eyebrow">YOUR CARRIER, YOUR PLAN</span><h2>Edit manifest</h2></div><button type="button" id="close-editor" class="quiet" aria-label="Close editor">Close</button></div><label>Operation<select name="mode" id="edit-mode"><option value="load">Load carrier</option><option value="unload">Unload carrier</option></select></label><p class="hint">Enter the stock you want left on the carrier. To unload everything, set each target to 0.</p><div id="edit-rows"></div><button type="button" id="add-row" class="quiet">+ Add commodity</button><p id="form-error" role="alert"></p><div class="dialog-actions"><span>Saves this manifest only. No in-game orders.</span><button class="primary" type="submit">Save manifest</button></div></form></dialog>
`;
Lab.card({
  id:'loading',requires:['loading'],
  mount(el){
    if(!document.getElementById('loading-native-style')){
      const css=document.createElement('link');css.id='loading-native-style';
      css.rel='stylesheet';css.href='/modules/loading/native.css';document.head.append(css);
    }
    el.classList.add('loading-desk');el.innerHTML=template;
    el._loadingCleanup=mountDesk(el);
  },
  render(){},
  unmount(el){el._loadingCleanup?.();el.classList.remove('loading-desk');}
});
