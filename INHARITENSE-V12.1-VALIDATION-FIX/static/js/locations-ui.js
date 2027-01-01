/* Shared location UI; no stock quantities are calculated on the client as authority. */
(() => {
  document.querySelectorAll('[data-location-form]').forEach(form => {
    const item = form.elements.inventory_id, source = form.querySelector('[data-stock-source]');
    if(!item || !source)return;
    const quantity=form.elements.quantity;
    const refresh = () => {
      const locs = JSON.parse(item.selectedOptions[0]?.dataset.locations || '[]');
      const previous = source.value;
      source.replaceChildren(new Option(locs.length ? 'Choose source location' : 'No stock at any location',''));
      locs.forEach(l=>source.add(new Option(l.location+' ('+l.quantity+' units)',l.location)));
      source.value=locs.some(l=>l.location===previous)?previous:locs.length===1?locs[0].location:'';
      const updateMax=()=>{if(quantity)quantity.max=locs.find(l=>l.location===source.value)?.quantity || '';};
      source.onchange=updateMax;updateMax();
    };
    item.addEventListener('change',refresh);
    form.addEventListener('reset',()=>setTimeout(refresh,0));
    refresh();
  });
  let active;
  document.addEventListener('click', e=>{
    const button=e.target.closest('[data-location-breakdown]');
    if(!button)return;
    active?.close();
    const dialog=document.createElement('dialog');
    active=dialog;dialog.className='notice-dialog location-breakdown-dialog';dialog.setAttribute('aria-label','Inventory location breakdown');
    const close=document.createElement('button');close.type='button';close.className='notice-x';close.textContent='×';close.setAttribute('aria-label','Close');
    const title=document.createElement('h2');title.className='notice-title';title.textContent='Location breakdown';
    const name=document.createElement('p');name.className='notice-message';name.textContent=button.dataset.itemName+' · '+button.dataset.total+' units on hand';
    const table=document.createElement('table');table.className='location-breakdown-table';
    const head=table.createTHead().insertRow();for(const label of ['Location','Quantity']){const th=document.createElement('th');th.textContent=label;head.append(th);}
    const body=table.createTBody();
    for(const loc of JSON.parse(button.dataset.locationBreakdown)){
      const row=body.insertRow();row.insertCell().textContent=loc.location;row.insertCell().textContent=loc.quantity;
    }
    const okay=document.createElement('button');okay.type='button';okay.className='btn-soft notice-ok';okay.textContent='Okay';
    dialog.append(close,title,name,table,okay);document.body.append(dialog);
    close.onclick=okay.onclick=()=>dialog.close();
    dialog.addEventListener('close',()=>{dialog.remove();active=null;button.focus();});
    dialog.showModal();okay.focus();
  });
})();
