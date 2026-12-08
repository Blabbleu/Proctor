function Inspector({j,dept,demo,groups,available,instance,openLog,close}) {
  const focusTarget = useRef(null);
  useLayoutEffect(() => { focusTarget.current?.focus(); }, [j?.id, dept]);
  const room=ROOMS[dept];
  const fields=j ? [['Room',room?.name],['Project',j.project],['Role',j.role],['State',label(j.state)],['Step',label(j.step)],['Round',j.round ?? '—'],['Model · assigned',j.model || 'Not recorded'],['Harness',j.harness || 'Not recorded']] : [];
  let seed=0; for(const c of (j?.id||'')) seed=(seed*31+c.charCodeAt(0))>>>0;
  const hair=['#674443','#3d3f49','#a56b48','#d8b18b'][seed%4],skin=['#e5b992','#c9926f','#ad7c63','#f0cba1'][(seed>>>3)%4];
  return h('aside',{className:'po-detail','aria-label':'Inspector'},
    button('Close inspector',close,{className:'po-btn po-close-inspector',ref:focusTarget}),
    h('div',{className:'po-inspector-head'},
      j && h('svg',{className:'po-portrait',viewBox:'0 0 16 16','aria-hidden':true},rect(3,2,10,7,hair),rect(4,5,8,6,skin),rect(3,3,9,3,hair),rect(2,11,12,5,room?.colour||'#d8a66f'),rect(5,7,1,1,'#30303c'),rect(10,7,1,1,'#30303c')),
      h('div',null,h('div',{className:'po-meta'},j ? (demo?'Sample assignment':'Assignment') : 'Room / '+(room?.name||'')),h('h2',null,j ? j.title : room?.title),j && h('span',{className:'po-state-chip','data-state':j.state},label(j.state)))),
    !j && h('p',{className:'po-desc'},room?.blurb),
    !j && room?.id==='server' && h('p',null,'Instance status: ',demo?'Sample':(instance?.status || 'unknown')),
    !j && room?.id!=='server' && h('p',{className:'po-desc'},available ? `${groups[dept]?.length || 0} ${room?.id==='lounge'?'waiting':'occupants'}` : 'Occupancy unavailable'),
    !j && groups[dept]?.map(v=>h('div',{key:v.id,className:'po-event'},v.title)),
    j && h('dl',null,fields.flatMap(([k,v])=>[h('dt',{key:k},k),h('dd',{key:k+'v'},v ?? '—')])),
    j && h('div',{className:'po-meta'},'Recorded events'),
    j && (j.events||[]).map((e,i)=>h('div',{key:i,className:'po-event'},h('time',null,demo?'Sample':when(e.ts)),label(e.kind))),
    j && !(j.events||[]).length && h('small',null,'No events recorded.'),
    j && button('Open logs',openLog,{className:'po-btn po-open-logs'})
  );
}