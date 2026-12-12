(function(){
  const home=document.getElementById('tp-home');
  if(!home || document.getElementById('banko-giris')) return;
  const section=document.createElement('section');
  section.className='tp-group'; section.id='banko-giris';
  const heading=document.createElement('h2'); heading.textContent='GÜNÜN BANKOLARI';
  const grid=document.createElement('div'); grid.className='tp-grid';
  const button=document.createElement('button'); button.type='button'; button.className='tp-tile';
  button.style.cssText='color:#ff5555;border:1px solid #ff5555';
  button.textContent='🔥 GÜNÜN BANKOLARI — 17 KAYNAK';
  button.onclick=()=>{location.href='./banko.html'};
  grid.append(button); section.append(heading,grid); home.prepend(section);
})();
