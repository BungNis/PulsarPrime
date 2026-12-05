/* PulsarPrime — World / Character co-builder tabs (SSE chat → harvest → feeds Play). */
(function(){
  const PANELS = {world:'panel-world', character:'panel-character'};
  const loaded  = {world:false, character:false};
  const sending = {world:false, character:false};

  function esc(s){return (s||'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));}
  function md(s){ return (window.mdToHtml ? window.mdToHtml(s) : esc(s).replace(/\n/g,'<br>')); }
  function panel(mode){ return document.getElementById(PANELS[mode]); }
  function chatEl(mode){ return panel(mode).querySelector('.b-chat'); }

  function bMsg(mode, role, text){
    const chat = chatEl(mode);
    const wrap = document.createElement('div'); wrap.className = 'b-msg ' + role;
    const bub  = document.createElement('div'); bub.className = 'b-bubble';
    if(role === 'ai'){ bub._raw = text || ''; bub.innerHTML = md(bub._raw); }
    else bub.textContent = text;
    wrap.appendChild(bub); chat.appendChild(wrap); chat.scrollTop = chat.scrollHeight;
    return bub;
  }
  function bSys(mode, text, cls){
    const chat = chatEl(mode);
    const d = document.createElement('div'); d.className = 'b-' + (cls || 'sys');
    if(text) d.textContent = text;
    chat.appendChild(d); chat.scrollTop = chat.scrollHeight; return d;
  }
  function setStat(mode, totals, undo){
    const p = panel(mode);
    if(totals) p.querySelector('.bh-stat').textContent =
      (mode === 'world') ? ('🌍 canon: ' + totals.world) : ('👤 ตัวละคร: ' + totals.characters);
    if(undo != null){ const ub = p.querySelector('.bh-undo'); ub.disabled = undo <= 0; ub.dataset.undo = undo; }
  }

  window.setTab = function(tab){
    if(['play','world','character'].indexOf(tab) < 0) tab = 'play';
    document.body.setAttribute('data-tab', tab);
    document.querySelectorAll('.mode-tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
    if(tab !== 'play' && !loaded[tab]){ loaded[tab] = true; loadBuild(tab); }
  };

  async function loadBuild(mode){
    const chat = chatEl(mode); chat.innerHTML = '';
    try{
      const d = await (await fetch('/api/build/history?mode=' + mode)).json();
      (d.turns || []).forEach(t => { if(t.author) bMsg(mode,'user',t.author); if(t.narrator) bMsg(mode,'ai',t.narrator); });
      setStat(mode, d.totals, d.undo);
      if(!(d.turns || []).length) bSys(mode, mode === 'world'
        ? 'แท็บโลก — ช่วยกันสร้างโลก (สถานที่ ประวัติศาสตร์ กลุ่มอำนาจ กฎ) แล้วโหมดเล่นจะใช้ได้ทันที'
        : 'แท็บตัวละคร — ช่วยกันสร้างตัวละคร/NPC (ตัวตน นิสัย น้ำเสียง แรงขับ) แล้วโหมดเล่นจะรู้จักพวกเขา');
    }catch(e){ bSys(mode, 'โหลดประวัติไม่ได้: ' + e); }
  }

  async function sendBuild(mode){
    if(sending[mode]) return;
    const p = panel(mode), ta = p.querySelector('textarea');
    const text = (ta.value || '').trim(); if(!text) return;
    sending[mode] = true; ta.value = ''; ta.style.height = 'auto';
    p.querySelector('.b-send').disabled = true;
    bMsg(mode, 'user', text);
    let typing = bSys(mode, '', 'spin'), aiBub = null;
    try{
      const res = await fetch('/api/build/send', {method:'POST',
        headers:{'Content-Type':'application/json'}, body:JSON.stringify({mode:mode, message:text})});
      const reader = res.body.getReader(), dec = new TextDecoder(); let buf = '';
      while(true){
        const {value, done} = await reader.read(); if(done) break;
        buf += dec.decode(value, {stream:true});
        let idx;
        while((idx = buf.indexOf('\n\n')) >= 0){
          const chunk = buf.slice(0, idx); buf = buf.slice(idx + 2);
          for(const line of chunk.split('\n')){
            if(!line.startsWith('data: ')) continue;
            let ev; try{ ev = JSON.parse(line.slice(6)); }catch(_){ continue; }
            if(ev.type === 'chat_chunk'){
              if(typing && typing.parentNode){ typing.remove(); typing = null; }
              if(!aiBub) aiBub = bMsg(mode, 'ai', '');
              aiBub._raw = (aiBub._raw || '') + ev.text; aiBub.innerHTML = md(aiBub._raw);
              chatEl(mode).scrollTop = chatEl(mode).scrollHeight;
            } else if(ev.type === 'harvest'){
              if(ev.summary) bSys(mode, '📝 ' + ev.summary, 'summary');
              if(ev.out_of_scope) bSys(mode, '(เรื่องนี้อยู่แท็บ ' + (ev.out_of_scope === 'world' ? 'โลก' : 'ตัวละคร') + ' — ยังไม่บันทึกที่นี่)');
              setStat(mode, ev.totals, null);
            } else if(ev.type === 'error'){ bSys(mode, 'ผิดพลาด: ' + ev.text); }
              else if(ev.type === 'warn'){ bSys(mode, '⚠ ' + ev.text); }
          }
        }
      }
    }catch(e){ bSys(mode, 'ส่งไม่สำเร็จ: ' + e); }
    finally{
      if(typing && typing.parentNode) typing.remove();
      try{ const d = await (await fetch('/api/build/history?mode=' + mode)).json(); setStat(mode, d.totals, d.undo); }catch(_){}
      sending[mode] = false; p.querySelector('.b-send').disabled = false; ta.focus();
    }
  }
  window.sendBuild = sendBuild;

  window.undoBuild = async function(mode){
    await (await fetch('/api/build/undo', {method:'POST',
      headers:{'Content-Type':'application/json'}, body:JSON.stringify({mode:mode})})).json();
    await loadBuild(mode);
  };

  // textarea auto-grow + Enter-to-send (Shift+Enter = newline)
  document.addEventListener('input', function(e){
    if(e.target.matches('.b-composer textarea')){
      e.target.style.height = 'auto';
      e.target.style.height = Math.min(e.target.scrollHeight, 160) + 'px';
    }
  });
  document.addEventListener('keydown', function(e){
    if(e.target.matches('.b-composer textarea') && e.key === 'Enter' && !e.shiftKey){
      e.preventDefault();
      sendBuild(e.target.closest('.build-panel').dataset.mode);
    }
  });
})();
