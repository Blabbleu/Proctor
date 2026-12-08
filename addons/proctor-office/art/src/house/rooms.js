// Signal House floor plan in world pixels (960 × 556), matching office-art.js.
// `name` stays the ledger department name; `label` is the sign on the floor plan.
// Desk slots are presentation positions, not a claim that a worker is really seated.
const WORLD_W = 960, WORLD_H = 556, HALL_Y = 282;
const seat = (x, y, s, dir) => ({x, y, seat: s, dir});
const ROOMS = [
  {id:'engineering',name:'Engineering',label:'Engineering',title:'The engineering floor',blurb:'Implementation and repair at the open-plan desk pods.',rect:{x:196,y:34,w:320,h:212},door:{x:323,y:HALL_Y},colour:'#d9783a',shade:'#a5582a',icon:'build',
    desks:[seat(238,73,'behind','down'),seat(288,73,'behind','down'),seat(358,73,'behind','down'),seat(408,73,'behind','down'),seat(238,158,'chair','up'),seat(288,158,'chair','up'),seat(358,158,'chair','up'),seat(408,158,'chair','up'),seat(292,205,'behind','down')]},
  {id:'research',name:'Research',label:'Research library',title:'The reading room',blurb:'Research assignments at the library reading table.',rect:{x:196,y:340,w:320,h:208},door:{x:322,y:HALL_Y},colour:'#7f6cc0',shade:'#5a4c8c',icon:'research',
    desks:[seat(336,437,'behind','down'),seat(378,437,'behind','down'),seat(420,437,'behind','down'),seat(352,476,'chair','up'),seat(394,476,'chair','up'),seat(436,476,'chair','up')]},
  {id:'verification',name:'Verification',label:'QA lab',title:'The QA lab',blurb:'Independent candidate checks, not a second coding agent.',rect:{x:526,y:34,w:190,h:212},door:{x:620,y:HALL_Y},colour:'#3f9a8c',shade:'#2c6e64',icon:'check',
    desks:[seat(571,172,'stand','up'),seat(643,172,'stand','up'),seat(572,94,'stand','up'),seat(662,94,'stand','up')]},
  {id:'operations',name:'Operations',label:'Release ops',title:'Release ops',blurb:'The supervisor stages work before it starts.',rect:{x:10,y:34,w:176,h:212},door:{x:142,y:HALL_Y},colour:'#c75454',shade:'#8f3b3b',icon:'dispatch',
    desks:[seat(68,93,'behind','down'),seat(134,93,'behind','down')]},
  {id:'review',name:'Review desk',label:'Code review',title:'The code review room',blurb:'Candidates are sent on for review; this does not imply a merge.',rect:{x:726,y:34,w:224,h:212},door:{x:865,y:HALL_Y},colour:'#d4a83a',shade:'#9c7a28',icon:'dispatch',
    desks:[seat(790,115,'behind','down'),seat(830,115,'behind','down'),seat(870,115,'behind','down'),seat(900,115,'behind','down'),seat(790,164,'chair','up'),seat(830,164,'chair','up'),seat(870,164,'chair','up')]},
  {id:'server',name:'Server room',label:'Server room',title:'The server room',blurb:'Supervisor instance status. Rack LEDs are decorative, not telemetry.',rect:{x:726,y:340,w:224,h:208},door:{x:834,y:HALL_Y},colour:'#6f9fd8',shade:'#4a6f9c',icon:'check',desks:[]},
  {id:'lounge',name:'Lounge',label:'Kitchen · queue',title:'The kitchen queue',blurb:'Queued and quota-waiting assignments wait in line here; they are not working.',rect:{x:10,y:340,w:176,h:208},door:{x:129,y:HALL_Y},colour:'#7d8595',shade:'#5a6170',icon:'dispatch',
    desks:[392,420,448,476,504,532].map(y=>seat(34,y,'stand','up'))},
];
function roomFor(job) {
  if (job.state === 'queued' || job.state === 'waiting_quota') return ROOMS[6];
  if (job.state === 'preparing') return ROOMS[3];
  if (job.state === 'validating') return ROOMS[2];
  if (job.state === 'publishing') return ROOMS[4];
  if (job.state === 'implementing' || job.state === 'repairing') return String(job.role || '').toLowerCase() === 'research' ? ROOMS[1] : ROOMS[0];
  return ROOMS.find(room => room.name === job.department) || ROOMS[0];
}
// Orthogonal route from a slot to the hallway, along aisles kept clear in office-art.js.
function roomPath(room, d) {
  const X = room.door.x, s = d.seat, p = [[d.x, d.y]];
  const via = (...pts) => [...p, ...pts, [X, HALL_Y]];
  switch (room.id) {
    case 'engineering': return s === 'chair' ? via([d.x,172],[X,172]) : d.y > 180 ? via([d.x,186],[X,186]) : via([d.x,62],[X,62]);
    case 'research': return s === 'chair' ? via([d.x,496],[296,496],[296,404],[X,404]) : via([d.x,404],[X,404]);
    case 'verification': return d.y > 150 ? via([d.x,200],[X,200]) : via([d.x,104],[607,104],[607,200],[X,200]);
    case 'operations': return via([d.x,78],[172,78],[172,150],[X,150]);
    case 'review': return s === 'chair' ? via([d.x,190],[X,190]) : via([d.x,100],[930,100],[930,190],[X,190]);
    case 'lounge': return via([60,d.y],[60,380],[X,380]);
    default: return via([X,d.y]);
  }
}
function walkRoute(from, a, to, b) {
  const pts = [...roomPath(from, a), ...roomPath(to, b).reverse()];
  return pts.filter((v, i) => !i || v[0] !== pts[i-1][0] || v[1] !== pts[i-1][1]);
}
// Footprints (feet space) of walls and furniture that a walking worker must not cross.
const OBSTACLES = [
  // partition between rooms and hallway, with door gaps
  ...[[10,120],[164,232],[492,592],[648,846],[884,950]].map(([a,b])=>({x:a,y:246,w:b-a,h:8})),
  ...[[10,110],[148,300],[344,812],[856,950]].map(([a,b])=>({x:a,y:306,w:b-a,h:34})),
  ...[186,516,716].flatMap(x=>[{x,y:0,w:10,h:246},{x,y:340,w:10,h:216}]),
  // engineering
  ...[214,264,334,384].flatMap(x=>[{x,y:78,w:48,h:20},{x,y:122,w:48,h:20}]),
  {x:270,y:210,w:44,h:20},{x:214,y:200,w:54,h:22},{x:410,y:208,w:48,h:18},{x:462,y:172,w:24,h:16},{x:500,y:118,w:12,h:16},
  // release ops
  {x:40,y:98,w:56,h:20},{x:110,y:98,w:48,h:20},{x:16,y:50,w:38,h:22},{x:156,y:176,w:26,h:16},{x:40,y:182,w:36,h:20},{x:156,y:52,w:26,h:20},
  // QA lab
  {x:532,y:52,w:80,h:20},{x:622,y:52,w:80,h:20},{x:548,y:130,w:46,h:22},{x:620,y:130,w:46,h:22},{x:678,y:144,w:30,h:20},{x:688,y:220,w:26,h:22},
  // code review
  {x:762,y:120,w:150,h:24},{x:898,y:204,w:40,h:20},{x:736,y:214,w:26,h:26},
  // research library
  {x:206,y:350,w:62,h:144},{x:312,y:440,w:124,h:20},{x:450,y:378,w:26,h:18},{x:452,y:428,w:16,h:18},{x:280,y:510,w:24,h:16},
  // kitchen
  {x:20,y:342,w:56,h:28},{x:80,y:350,w:20,h:22},{x:72,y:398,w:36,h:20},{x:96,y:460,w:48,h:18},{x:106,y:488,w:28,h:16},{x:160,y:396,w:20,h:24},{x:152,y:460,w:26,h:24},
  // hallway decor
  {x:40,y:296,w:50,h:10},{x:96,y:280,w:12,h:12},{x:888,y:280,w:26,h:14},{x:918,y:280,w:26,h:14},
];
