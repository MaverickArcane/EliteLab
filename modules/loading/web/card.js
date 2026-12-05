(() => {
  Lab.card({id:'loading',requires:['loading'],async mount(el){
    const generation=el._loadingGeneration=(el._loadingGeneration||0)+1;
    const root=el.shadowRoot||el.attachShadow({mode:'open'});
    root.textContent='Loading carrier desk...';
    try{
      const [response,desk]=await Promise.all([fetch('/modules/loading/index.html'),import('/modules/loading/desk.js')]);
      if(!response.ok)throw Error('Cannot load desk');
      const html=await response.text();
      if(el._loadingGeneration!==generation)return;
      const doc=new DOMParser().parseFromString(html,'text/html');
      const css=document.createElement('link');css.rel='stylesheet';css.href='/modules/loading/desk.css';
      root.replaceChildren(css,...[...doc.body.children].filter(n=>n.tagName!=='SCRIPT'));
      el._loadingCleanup=desk.mountDesk(root);
    }catch(e){if(el._loadingGeneration===generation)root.textContent=e.message;}
  },render(){},unmount(el){el._loadingGeneration++;el._loadingCleanup?.();}});
})();
