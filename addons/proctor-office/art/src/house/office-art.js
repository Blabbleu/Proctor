// Generated from the approved Signal House sketch by art/tools/port_sketch.py.
// Procedural pixel art: the static building is baked once, then screens, LEDs,
// sky, decorative ambient figures and lighting are drawn per frame.
// Ambient figures and the cat are decoration, not jobs.
const OFFICE_ART = (() => {
const WW=960,WH=556,OL='#12131b';
let g,G,T=0,tod='day',anim=true;
const R=(x,y,w,h,c)=>{if(w<=0||h<=0)return;g.fillStyle=c;g.fillRect(Math.round(x),Math.round(y),Math.round(w),Math.round(h))};
let seed=11;const rnd=()=>{seed=(seed*1664525+1013904223)>>>0;return seed/4294967296};const pick=a=>a[(rnd()*a.length)|0];
const hex=c=>{c=c.replace('#','');return[0,2,4].map(i=>parseInt(c.slice(i,i+2),16))};
const shade=(c,f)=>{const q=v=>Math.max(0,Math.min(255,Math.round(v*f))).toString(16).padStart(2,'0');const[r,gg,b]=hex(c);return'#'+q(r)+q(gg)+q(b)};
const clip=(x,y,w,h,f)=>{g.save();g.beginPath();g.rect(x,y,w,h);g.clip();f();g.restore()};
function outline(c,col){const x=c.getContext('2d'),W=c.width,H=c.height,d=x.getImageData(0,0,W,H),a=d.data,o=new Uint8ClampedArray(a),[r,gg,b]=hex(col);
 for(let y=0;y<H;y++)for(let i=0;i<W;i++){const k=(y*W+i)*4;if(a[k+3]>40)continue;const n=(i>0&&a[k-1]>40)||(i<W-1&&a[k+7]>40)||(y>0&&a[k-W*4+3]>40)||(y<H-1&&a[k+W*4+3]>40);if(n){o[k]=r;o[k+1]=gg;o[k+2]=b;o[k+3]=255}}
 x.putImageData(new ImageData(o,W,H),0,0)}
function spr(w,h,fn,ol=OL){const c=document.createElement('canvas');c.width=w+2;c.height=h+2;const prev=g;g=c.getContext('2d');g.translate(1,1);fn(w,h);g=prev;if(ol)outline(c,ol);c.w=w;c.h=h;return c}
const BOOKS=['#b94a48','#3f7f8c','#d19a4a','#5b6aa8','#8a4f7a','#6f8f4a','#d9c9a0','#2f3f6a','#c46a3a'];
const G3=['#244f33','#2f6b3f','#3f8a4f','#5fae5f','#93d27f'];

/* ================= sprites ================= */
const S={};
S.desk=(w=48,top='#c8955e',kb=true)=>spr(w,28,()=>{R(0,0,w,14,top);R(0,0,w,2,shade(top,1.16));for(let i=0;i<w-8;i+=12)R(i+3,5+(i/12%2)*3,7,1,shade(top,.9));R(0,14,w,6,shade(top,.7));R(0,14,w,1,shade(top,.56));R(2,20,4,8,'#4a4f5e');R(w-6,20,4,8,'#4a4f5e');R(3,20,1,8,'#6b7182');R(w-5,20,1,8,'#6b7182');if(kb){R(w/2-8,8,16,4,'#d8d3c6');R(w/2-8,8,16,1,'#f1ede3');for(let i=0;i<14;i+=2)R(w/2-7+i,10,1,1,'#9e9888');R(w/2+11,8,4,3,'#d8d3c6')}});
S.crt=spr(20,22,()=>{R(1,0,18,15,'#e6e0cf');R(1,0,18,1,'#fbf7ec');R(16,1,3,14,'#c3bba6');R(3,2,13,10,'#2a3040');R(1,15,18,2,'#c3bba6');R(6,17,8,2,'#b0a892');R(4,19,12,3,'#d8d1bd');R(4,19,12,1,'#efe9da');R(14,13,2,1,'#6fd06a')});
S.flat=spr(24,18,()=>{R(0,0,24,14,'#24272f');R(0,0,24,1,'#3c4150');R(2,2,20,10,'#1a2a3a');R(10,14,4,2,'#3a3f4c');R(6,16,12,2,'#2e323c');R(6,16,12,1,'#474c5a')});
S.monBack=spr(20,15,()=>{R(1,0,18,10,'#3a3f4c');R(1,0,18,1,'#5a6070');for(let i=4;i<16;i+=3)R(i,3,1,4,'#2b2f39');R(8,10,4,3,'#2b2f39');R(5,13,10,2,'#2b2f39')});
S.chair=(c='#5fa86a')=>spr(14,16,()=>{R(1,0,12,6,shade(c,.78));R(2,1,10,1,shade(c,1.1));R(0,6,14,5,c);R(1,6,12,1,shade(c,1.25));R(0,10,14,1,shade(c,.7));R(6,11,2,3,'#4a4f5e');R(1,14,12,2,'#3a3f4c');R(1,14,2,2,'#22252e');R(11,14,2,2,'#22252e')});
S.woodChair=spr(12,18,()=>{R(1,0,10,9,'#8a5a36');R(2,1,2,7,'#a8744a');R(5,1,2,7,'#a8744a');R(8,1,2,7,'#a8744a');R(0,8,12,4,'#b07a4c');R(0,8,12,1,'#cc9562');R(1,12,2,6,'#6b4428');R(9,12,2,6,'#6b4428')});
S.plant=(pot='#b8693e')=>spr(26,36,()=>{const leaf=(x,y,dx,dy,n)=>{for(let i=0;i<n;i++){const c=G3[Math.min(4,1+(i>>1))];R(x+dx*i,y+dy*i,3,2,c);if(i>2)R(x+dx*i+1,y+dy*i,1,1,G3[4])}};
 [[13,24,-1.2,-1.5,10],[13,24,1.2,-1.5,10],[13,24,0,-2.1,10],[13,24,-2,-.9,8],[13,24,2,-.9,8],[13,24,-1.7,-2,8],[13,24,1.7,-2,8],[13,24,-.5,-1.9,9],[13,24,.6,-1.8,9]].forEach(a=>leaf(...a));
 R(6,24,14,12,pot);R(6,24,14,2,shade(pot,1.2));R(7,26,1,9,shade(pot,1.25));R(17,25,3,11,shade(pot,.72));R(5,22,16,3,shade(pot,1.05));R(5,22,16,1,shade(pot,1.3))});
S.hang=spr(20,26,()=>{R(9,0,2,4,'#6b7182');R(4,4,12,7,'#e8e2d4');R(4,4,12,1,'#fff');R(13,5,3,6,'#bdb6a6');for(let i=0;i<7;i++){R(2+((i*5)%15),9+i*2,3,3,G3[1+(i%3)]);R(5+((i*7)%11),12+i*2,2,2,G3[2+(i%3)])}R(3,18,2,6,G3[2]);R(15,17,2,8,G3[3]);R(9,20,2,5,G3[1])});
S.wallShelf=(w=54)=>spr(w,24,()=>{for(const sy of [0,12]){let x=2;while(x<w-4){const bw=2+(rnd()*2|0),bh=7+(rnd()*3|0),c=pick(BOOKS);if(rnd()<.08){R(x,sy+10-3,6,3,'#e8dfc6');x+=7;continue}R(x,sy+10-bh,bw,bh,c);R(x,sy+10-bh,1,bh,shade(c,1.3));if(bh>8)R(x,sy+12-bh,bw,1,'#e9d9a0');x+=bw}R(0,sy+10,w,2,'#9a6a44');R(0,sy+10,w,1,'#c08a5a')}});
S.bookcase=(w=60)=>spr(w,36,()=>{R(0,0,w,4,'#7a5236');R(0,0,w,1,'#a07048');R(0,4,w,32,'#4a2f1c');R(0,4,2,32,'#6b4428');R(w-2,4,2,32,'#3a2416');for(const sy of [6,21]){let x=3;while(x<w-4){const bw=2+(rnd()*3|0),bh=8+(rnd()*4|0),c=pick(BOOKS);R(x,sy+12-bh,bw,bh,c);R(x,sy+12-bh,1,bh,shade(c,1.3));R(x,sy+13-bh,bw,1,shade(c,.75));x+=bw+(rnd()<.08?3:0)}R(2,sy+12,w-4,2,'#7a5236')}});
S.frame=(w,h,k)=>spr(w,h,()=>{R(0,0,w,h,'#b88a3a');R(0,0,w,1,'#e6c070');R(1,1,w-2,h-2,'#7a5a24');const x=2,y=2,iw=w-4,ih=h-4;
 if(k==='land'){R(x,y,iw,ih,'#8ec5e8');R(x,y+ih*.55,iw,ih*.45,'#6aa04a');R(x+iw*.2,y+ih*.4,iw*.4,ih*.3,'#4f8a3a');R(x+iw*.65,y+2,3,3,'#f4e07a');R(x,y+ih-2,iw,2,'#c9a060')}
 else if(k==='port'){R(x,y,iw,ih,'#2a2430');R(x+iw/2-3,y+3,6,6,'#d9b38a');R(x+iw/2-5,y+9,10,ih-9,'#5a3a6a');R(x+iw/2-4,y+2,8,3,'#3a2a20')}
 else{R(x,y,iw,ih,'#e9e2cf');R(x+2,y+2,iw/2,ih/2,'#d65a4a');R(x+iw/2,y+ih/2-1,iw/2-2,ih/2-1,'#3a6aa8');R(x+iw/3,y+ih/3,4,4,'#e8c040')}});
S.clock=spr(14,14,()=>{g.fillStyle='#e9e5da';g.beginPath();g.arc(7,7,7,0,7);g.fill();g.fillStyle='#c9c3b2';g.beginPath();g.arc(7,7,7,0.5,2.5);g.fill();g.fillStyle='#f6f3ea';g.beginPath();g.arc(7,7,5.5,0,7);g.fill();R(7,3,1,4,'#2a2d38');R(7,7,3,1,'#2a2d38');R(7,7,1,1,'#c04040')});
S.couchF=(w=46,c='#b53a4e')=>spr(w,22,()=>{R(0,0,w,10,shade(c,.85));R(2,1,w-4,1,shade(c,1.15));R(0,9,w,9,c);R(3,10,(w-8)/2,6,shade(c,1.12));R(w/2+1,10,(w-8)/2,6,shade(c,1.12));R(3,10,(w-8)/2,1,shade(c,1.3));R(w/2+1,10,(w-8)/2,1,shade(c,1.3));R(0,3,4,15,shade(c,.75));R(w-4,3,4,15,shade(c,.75));R(0,18,w,2,shade(c,.6));R(2,20,3,2,'#2b2228');R(w-5,20,3,2,'#2b2228')});
S.couchB=(w=46,c='#b53a4e')=>spr(w,16,()=>{R(0,0,w,12,shade(c,.92));R(0,0,w,2,shade(c,1.2));R(0,12,w,2,shade(c,.62));R(0,0,4,14,shade(c,.75));R(w-4,0,4,14,shade(c,.75));R(2,14,3,2,'#2b2228');R(w-5,14,3,2,'#2b2228')});
S.couchS=(h=40,c='#b53a4e',flip)=>spr(16,h,()=>{const X=flip?0:6;R(X,0,10,h,shade(c,.85));R(flip?10:0,4,6,h-8,c);R(flip?10:0,4,6,1,shade(c,1.3));R(X+(flip?0:0),0,10,2,shade(c,1.15));R(0,h-2,16,2,shade(c,.6))});
S.coffeeTable=spr(28,20,()=>{R(0,0,28,12,'#c8955e');R(0,0,28,2,'#e2b07a');R(0,12,28,4,'#8a5a36');R(2,16,3,4,'#6b4428');R(23,16,3,4,'#6b4428');R(10,3,6,5,'#eeeae0');R(10,3,6,1,'#fff');R(16,4,2,3,'#eeeae0');R(11,4,4,1,'#6b4428');R(19,6,6,3,'#d65a4a')});
S.rug=(w,h,c,b)=>spr(w,h,()=>{R(0,0,w,h,b);R(3,3,w-6,h-6,c);R(5,5,w-10,h-10,shade(c,1.12));for(let i=7;i<w-7;i+=6){R(i,5,2,2,b);R(i,h-7,2,2,b)}for(let j=9;j<h-9;j+=6){R(5,j,2,2,b);R(w-7,j,2,2,b)}R(w/2-6,h/2-3,12,6,b);R(w/2-4,h/2-2,8,4,shade(c,1.25))},null);
S.rack=spr(22,44,()=>{R(0,0,22,4,'#2e333e');R(0,0,22,1,'#4a5160');R(0,4,22,40,'#1b1e26');R(1,4,1,40,'#2e333e');for(let r=0;r<8;r++){R(3,6+r*4.8,16,3,'#2a2f3a');R(3,6+r*4.8,16,1,'#3a404c');R(15,7+r*4.8,3,1,'#181a20')}R(2,41,4,3,'#101216');R(16,41,4,3,'#101216')});
S.bench=(w=80)=>spr(w,30,()=>{R(0,0,w,12,'#eef0ec');R(0,0,w,2,'#ffffff');R(0,12,w,14,'#b9c0c4');R(0,12,w,1,'#8e959a');for(let i=4;i<w-12;i+=20){R(i,15,16,9,'#cfd5d8');R(i,15,16,1,'#e6eaec');R(i+7,18,3,1,'#6b7280')}R(0,26,w,4,'#6b7280');
 R(6,-6+6,4,6,'#9fd6e8');R(6,0,4,1,'#d8f2fa');R(12,-2+4,3,6,'#f2a6c0');R(12,2,3,1,'#fbd4e2');
 R(w-26,-6+6,10,6,'#3a3f4a');R(w-23,-1,4,2,'#3a3f4a');R(w-22,-3,2,3,'#565c6a');R(w-26,4,10,2,'#565c6a'); // microscope
 R(30,2,14,7,'#444a56');R(31,3,12,4,'#0f1a20')});
S.rig=spr(64,48,()=>{R(0,10,64,30,'#c9ced1');R(0,10,64,2,'#eef1f2');R(0,40,64,6,'#7f868c');R(4,0,24,14,'#3a3f4a');R(5,1,22,11,'#0f1a20');R(34,2,26,10,'#3a3f4a');R(35,3,24,8,'#0f1a20');for(let i=0;i<5;i++){g.fillStyle='#565c6a';g.beginPath();g.arc(8+i*12,24,4,0,7);g.fill();R(8+i*12,21,1,3,'#e8c040')}R(4,32,56,4,'#2a2f3a');R(2,46,6,2,'#3a3f4a');R(56,46,6,2,'#3a3f4a')});
S.stand=spr(46,34,()=>{R(0,18,46,8,'#5a606c');R(0,18,46,1,'#7a8090');R(0,26,46,3,'#3a3f4a');R(3,29,3,5,'#2e323c');R(40,29,3,5,'#2e323c');R(2,2,18,14,'#24272f');R(3,3,16,11,'#0f1a20');R(9,16,4,2,'#24272f');R(23,4,9,14,'#24272f');R(24,5,7,11,'#0f1a20');R(36,8,8,10,'#24272f');R(37,9,6,8,'#0f1a20')});
S.tv=spr(110,24,()=>{R(0,0,110,24,'#14161c');R(0,0,110,1,'#3a3f4c');R(3,3,104,18,'#0f1a20')});
S.execDesk=spr(100,32,()=>{const c='#6b3f28';R(0,0,100,16,c);R(0,0,100,2,shade(c,1.3));for(let i=6;i<92;i+=14)R(i,6,8,1,shade(c,.85));R(0,16,100,14,shade(c,.75));R(0,16,100,1,shade(c,.6));R(8,19,22,9,shade(c,.85));R(70,19,22,9,shade(c,.85));R(18,23,3,1,'#d9b23d');R(80,23,3,1,'#d9b23d');R(2,30,4,2,'#2b1e16');R(94,30,4,2,'#2b1e16');
 R(10,4,12,8,'#f2eee4');R(11,5,10,1,'#9a9488');R(11,7,8,1,'#9a9488');R(76,3,5,7,'#2f6b3f');R(75,2,7,2,'#e8c040');R(84,6,8,4,'#c04040');R(85,4,6,2,'#6b4428')});
S.stampTable=spr(46,26,()=>{R(0,0,46,12,'#c8955e');R(0,0,46,2,'#e2b07a');R(0,12,46,6,'#8a5a36');R(2,18,3,8,'#6b4428');R(41,18,3,8,'#6b4428');R(4,2,14,9,'#f2eee4');R(5,3,14,9,'#e6e1d4');R(6,5,9,1,'#a39e90');R(24,3,8,6,'#3a7a4a');R(25,4,6,1,'#5fae6f');R(35,2,8,9,'#6b7182');R(36,3,6,3,'#3a3f4c');R(37,6,4,5,'#c04040')});
S.metalShelf=(w=62)=>spr(w,42,()=>{R(0,0,3,42,'#6b7280');R(w-3,0,3,42,'#6b7280');for(const sy of [8,22,36]){R(0,sy,w,3,'#8a92a0');R(0,sy,w,1,'#aab2c0')}for(const sy of [8,22,36]){let x=4;while(x<w-12){const s=8+(rnd()*5|0);const by=sy-s+1;R(x,by,s+2,s-1,'#b98550');R(x,by,s+2,1,'#d6a26a');R(x+(s>>1),by,2,s-1,'#e2cf9a');R(x+s+1,by,1,s-1,'#8a5a32');x+=s+4}}});
S.parcel=(done)=>spr(12,10,()=>{R(0,0,12,10,done?'#cfa26a':'#b98550');R(0,0,12,2,done?'#e6c08a':'#d6a26a');R(5,0,2,10,'#e2cf9a');R(10,1,2,9,'#8a5a32');if(done){R(1,4,4,4,'#3f9a5a');R(2,5,2,1,'#bff0c8')}else R(1,5,3,2,'#f2eee4')});
S.counter=(w=110)=>spr(w,24,()=>{R(0,0,w,10,'#9aa3b0');R(0,0,w,2,'#c4ccd6');R(0,10,w,14,'#5a6270');R(0,10,w,1,'#434a56');for(let i=6;i<w-6;i+=18)R(i,13,12,8,'#4c5360');R(4,22,w-8,2,'#2e333c')});
S.scale=spr(16,12,()=>{R(0,4,16,8,'#3a3f4a');R(1,2,14,3,'#9aa3b0');R(3,6,10,4,'#0f1a20');R(4,7,6,2,'#6fd06a')});
S.hopper=spr(42,40,()=>{R(0,0,42,10,'#6b7280');R(0,0,42,2,'#9aa3b0');R(4,10,34,16,'#4a505c');R(10,26,22,10,'#3a3f4a');R(14,36,14,4,'#2a2e36');R(6,12,30,2,'#e2b23c');for(let i=6;i<36;i+=6)R(i,12,3,2,'#22252c')});
S.chest=spr(30,36,()=>{R(0,0,30,32,'#c0392f');R(0,0,30,2,'#e05a4a');for(let r=0;r<5;r++){R(2,4+r*5.5,26,4,'#a3302a');R(11,5+r*5.5,8,1,'#d8d8d8')}R(2,32,4,4,'#2a2d36');R(24,32,4,4,'#2a2d36')});
S.workbench=spr(74,30,()=>{R(0,0,74,12,'#a8774e');R(0,0,74,2,'#c99467');R(0,12,74,4,'#74502f');R(2,16,4,14,'#4a4f5e');R(68,16,4,14,'#4a4f5e');R(6,24,62,2,'#4a4f5e');R(6,-2+2,12,8,'#5a606c');R(8,1,8,3,'#8a92a0');R(40,0,18,10,'#3a3f4a');R(42,2,14,6,'#e8c040');R(26,4,10,2,'#c04040');R(28,3,2,4,'#7a5236')});
S.rollBoard=spr(54,40,()=>{R(0,0,54,28,'#7d8394');R(2,2,50,24,'#f3f4f1');R(6,6,20,2,'#3f7fc0');R(6,10,14,2,'#3f7fc0');R(30,6,16,10,'#e8c040');R(31,7,14,8,'#f3f4f1');R(32,9,10,1,'#c05050');R(6,16,30,2,'#c05050');R(6,20,24,2,'#3f8f6a');R(8,28,2,10,'#5a606c');R(44,28,2,10,'#5a606c');R(4,38,10,2,'#2a2d36');R(40,38,10,2,'#2a2d36')});
S.cork=spr(46,22,()=>{R(0,0,46,22,'#7a5a3a');R(1,1,44,20,'#c49a64');for(let i=0;i<5;i++){const x=3+i*8.5,y=3+(i%2)*6;R(x,y,8,9,pick(['#f2e7c6','#f0b6a0','#a7d1c6','#f4d56b','#cfe0f5']));R(x+3,y,2,2,'#c04040');R(x+1,y+4,5,1,'#8a8478');R(x+1,y+6,4,1,'#8a8478')}g.strokeStyle='#c04040';g.lineWidth=1;g.beginPath();g.moveTo(7,5);g.lineTo(24,11);g.lineTo(41,6);g.stroke()});
S.peg=spr(58,22,()=>{R(0,0,58,22,'#c9a77a');for(let j=2;j<22;j+=3)for(let i=2;i<58;i+=3)R(i,j,1,1,'#a08458');R(5,3,2,14,'#7a5236');R(3,3,6,4,'#5a606c');R(14,3,3,12,'#c04040');R(13,14,5,4,'#c04040');R(24,4,10,3,'#8a92a0');R(26,7,2,9,'#8a92a0');R(40,3,2,10,'#3f7fc0');R(38,12,6,5,'#e8c040');R(50,4,4,14,'#3a3f4a')});
S.whiteboard=spr(70,22,()=>{R(0,0,70,22,'#7d8394');R(2,2,66,17,'#f3f4f1');R(5,5,18,1,'#3f7fc0');R(5,8,12,1,'#3f7fc0');R(28,4,14,10,'#c05050');R(29,5,12,8,'#f3f4f1');R(31,8,6,1,'#c05050');R(48,6,16,1,'#3f8f6a');R(48,10,12,1,'#3f8f6a');R(48,14,8,1,'#3f8f6a');R(2,19,66,3,'#5a606c');R(10,19,6,2,'#c05050');R(20,19,6,2,'#3f7fc0')});
S.poster=spr(26,22,()=>{R(0,0,26,22,'#f3f1e6');R(0,0,26,4,'#2f8a5a');g.fillStyle='#e8c040';g.beginPath();g.moveTo(13,6);g.lineTo(21,19);g.lineTo(5,19);g.fill();R(12,10,2,5,'#2a2d38');R(12,16,2,2,'#2a2d38')});
S.flasks=spr(56,16,()=>{R(0,12,56,4,'#e6e8e3');R(0,12,56,1,'#fff');const F=[['#9fd6e8',6],['#f2a6c0',9],['#b8e88a',5],['#e8c040',8],['#c0a0f0',7]];F.forEach(([c,h],i)=>{const x=3+i*11;R(x+2,12-h-3,3,3,'#d8eef4');R(x,12-h,7,h,c);R(x,12-h,7,1,shade(c,1.2));R(x+1,12-h+1,1,h-2,'rgba(255,255,255,.5)')})});
S.extinguisher=spr(8,18,()=>{R(1,3,6,14,'#c0392f');R(2,3,1,14,'#e05a4a');R(2,0,4,3,'#3a3f4a');R(5,1,3,2,'#3a3f4a')});
S.fridge=spr(20,40,()=>{R(0,0,20,40,'#dfe3e6');R(0,0,20,2,'#fff');R(0,14,20,1,'#a9b0b5');R(16,4,2,8,'#8e959a');R(16,18,2,12,'#8e959a');R(4,4,5,4,'#f4d56b');R(3,20,6,5,'#a7d1c6')});
S.kitchen=spr(56,28,()=>{R(0,0,56,10,'#e6e8e3');R(0,0,56,2,'#fff');R(0,10,56,18,'#5a7a9a');R(0,10,56,1,'#4a6680');for(let i=3;i<53;i+=13){R(i,13,11,12,'#6a8aaa');R(i+4,17,3,1,'#d8d8d8')}R(30,2,16,6,'#a9b0b5');R(31,3,14,4,'#7a8590');R(37,-2+2,2,3,'#a9b0b5')});
S.coffee=spr(16,22,()=>{R(0,0,16,22,'#2d313a');R(0,0,16,2,'#4a505c');R(2,3,12,5,'#4a505c');R(3,4,4,3,'#e05a4a');R(4,10,8,8,'#15171c');R(6,14,4,4,'#eeeae0');R(0,20,16,2,'#1b1d22')});
S.cooler=spr(12,30,()=>{R(1,0,10,12,'#8ec8f0');R(2,1,3,10,'#c8e8fa');R(0,12,12,18,'#e6e8e3');R(0,12,12,1,'#fff');R(3,16,2,2,'#3f7fc0');R(7,16,2,2,'#c05050')});
S.arcade=spr(20,36,()=>{R(0,0,20,36,'#3a2e6e');R(0,0,20,1,'#5a4a9e');R(2,2,16,4,'#e05a8a');R(2,8,16,12,'#14121e');R(0,22,20,4,'#2a2050');R(5,23,2,2,'#e05a4a');R(10,23,2,2,'#3fc0e0');R(14,23,2,2,'#e8c040');R(2,28,16,8,'#2a2050')});
S.globe=spr(16,26,()=>{g.fillStyle='#3f7fb0';g.beginPath();g.arc(8,8,7,0,7);g.fill();R(4,4,4,3,'#6aa04a');R(9,8,4,4,'#6aa04a');R(5,11,3,2,'#6aa04a');R(3,3,2,2,'#bfe0f5');R(7,15,2,6,'#b88a3a');R(3,21,10,3,'#7a5a24');g.strokeStyle='#b88a3a';g.beginPath();g.arc(8,8,8.5,-1,2.2);g.stroke()});
S.floorLamp=spr(14,44,()=>{R(1,0,12,8,'#e9d39a');R(2,0,10,1,'#fbeec4');R(6,8,2,32,'#3a3f4a');R(2,40,10,4,'#3a3f4a')});
S.armchair=spr(26,24,()=>{const c='#4f6a5a';R(0,0,26,10,shade(c,.85));R(2,1,22,1,shade(c,1.2));R(0,10,26,9,c);R(4,11,18,6,shade(c,1.15));R(0,3,5,16,shade(c,.75));R(21,3,5,16,shade(c,.75));R(2,19,3,5,'#3a2a1e');R(21,19,3,5,'#3a2a1e')});
S.readTable=spr(124,28,()=>{const c='#8a5a36';R(0,0,124,14,c);R(0,0,124,2,shade(c,1.25));for(let i=4;i<120;i+=16)R(i,6,10,1,shade(c,.85));R(0,14,124,5,shade(c,.7));R(3,19,4,9,'#5a3a22');R(117,19,4,9,'#5a3a22');R(58,19,6,9,'#5a3a22');
 for(const lx of [16,58,100]){R(lx,0-0,10,4,'#2f6b3f');R(lx,0,10,1,'#5fae6f');R(lx+4,4,2,4,'#b88a3a');R(lx+1,8,8,2,'#b88a3a')}R(30,6,14,6,'#f2eee4');R(37,6,1,6,'#b9b4a6');R(76,5,12,7,'#c94a48');R(77,6,10,1,'#e07a70')});
S.console=spr(40,30,()=>{R(0,8,40,14,'#5a606c');R(0,8,40,2,'#7a8090');R(0,22,40,8,'#3a3f4a');R(4,0,32,12,'#24272f');R(5,1,30,9,'#0f1a20');R(4,13,32,4,'#2a2e36')});
S.ac=spr(36,26,()=>{R(0,0,36,26,'#b9c0c4');R(0,0,36,2,'#dfe3e6');for(let j=4;j<22;j+=3)R(3,j,30,1,'#8e959a');R(28,4,5,4,'#3a3f4a')});
S.trash=spr(12,14,()=>{R(0,0,12,3,'#7a8090');R(1,3,10,11,'#5a606c');R(2,4,1,9,'#7a8090');R(5,4,1,9,'#4a505c');R(8,4,1,9,'#4a505c')});
S.crate=spr(18,16,()=>{R(0,0,18,16,'#b98550');R(0,0,18,2,'#d6a26a');R(0,7,18,2,'#8a5a32');R(8,0,2,16,'#e2cf9a');R(16,1,2,15,'#8a5a32')});
S.stool=spr(10,12,()=>{R(0,0,10,4,'#3a3f4a');R(0,0,10,1,'#5a606c');R(4,4,2,6,'#7a8090');R(1,10,8,2,'#3a3f4a')});
S.cartBox=spr(28,22,()=>{R(0,4,28,12,'#5a606c');R(0,4,28,2,'#7a8090');R(3,0,10,8,'#b98550');R(15,1,9,7,'#b98550');R(3,0,10,1,'#d6a26a');R(2,16,4,6,'#2a2d36');R(22,16,4,6,'#2a2d36')});
S.window=(w=54,h=20)=>spr(w,h+3,()=>{R(0,0,w,h,'#e6e2d6');R(0,0,w,1,'#ffffff');R(2,2,w-4,h-4,'#000');R(w/2-1,2,2,h-4,'#e6e2d6');R(2,h/2-1,w-4,2,'#e6e2d6');R(-1,h,w+2,3,'#cfc9ba');R(-1,h,w+2,1,'#f1ede3')});
const CAT=f=>spr(16,10,()=>{const c='#e08a3c',d='#b8662a';R(2,3,10,5,c);R(2,3,10,1,'#f2a85a');R(4,4,2,1,d);R(8,4,2,1,d);R(11,0,5,5,c);R(11,0,1,1,c);R(15,0,1,1,c);R(13,2,1,1,'#2a2d38');R(0,1,2,4,c);if(f===2){R(2,8,10,2,c)}else{R(3+f,8,2,2,d);R(9-f,8,2,2,d)}});
S.cat=[CAT(0),CAT(1),CAT(2)];

/* characters */
const FRONT=["....hhhhhh....","..hhhhhhhhhh..",".hhhhhhhhhhhh.",".hhhhhhhhhhhh.","hhhhsssssshhhh","hhhssssssssshh","hhsssssssssshh","hhsssesssesshh","hhsssesssesshh",".hssssssssssh.",".hsSssmmssSsh.","..ssssssssss..","...SSssssSS...",".....ssss.....","...tttttttt...","..tttttttttt..",".tTttttttttTt.",".tTttttttttTt.",".sTttttttttTs.","..PppppppppP..","..pppPPPPppp.."];
const BACK=["....hhhhhh....","..hhhhhhhhhh..",".hhhhhhhhhhhh.",".hhhhhhhhhhhh.","hhhhhhhhhhhhhh","hhhhhhhhhhhhhh","hhhhhhhhhhhhhh","hhHhhhhhhhhHhh","hhHhhhhhhhhHhh",".hHhhhhhhhhHh.",".hhHhhhhhhHhh.","..hhhhhhhhhh..","...SSssssSS...",".....ssss.....","...tttttttt...","..tttttttttt..",".tTttttttttTt.",".tTttttttttTt.",".sTttttttttTs.","..PppppppppP..","..pppPPPPppp.."];
const SIDE=[".....hhhhh....","...hhhhhhhhh..","..hhhhhhhhhhh.","..hhhhhhhhhhh.",".hhhhhhhssssh.",".hhhhhhsssssss",".hhhhhssssssss",".hhHhhssssesss",".hhHhhssssesss","..hhhsssssssss","..hhssssssmss.","...ssssssssss.","....SSsssss...","......ssss....",".....tttttt...","....tttttttt..","....ttTttttt..","....ttTttttt..","....ttsttttt..","....PppppppP..",".....pppppp..."];
const LEGS={f0:["..ppp....ppp..","..ppp....ppp..","..kkk....kkk.."],f1:["..ppp....ppp..","..ppp....kkk..","..kkk........."],f2:["..ppp....ppp..","..kkk....ppp..",".........kkk.."],
 s0:[".....pp..pp...",".....pp..pp...",".....kkk.kkk.."],s1:["....pp....pp..","...pp......pp.","...kkk.....kkk"],s2:[".....pppp.....",".....pppp.....",".....kkkk....."]};
const HAIR=[['#3b2a24','#24180f'],['#7a4a2c','#553220'],['#1e2030','#0f1018'],['#d8a85a','#a87a38'],['#a83e2e','#7a2a1e'],['#e2dccc','#b9b1a0'],['#2a3a6a','#1a2448']];
const SKIN=[['#f4d2ac','#dcae86'],['#e0ae84','#c08a60'],['#b47a56','#946040'],['#7e5238','#5e3c28']];
const ROLE={eng:'#d9783a',res:'#7f6cc0',qa:'#3f9a8c',ops:'#c75454',rev:'#d4a83a',idle:'#7d8595'};
const cache=new Map();
function charSprite(o,dir,step,seated,sel){
 const key=[o.c,o.role,o.long,dir,step,seated,sel].join('|');if(cache.has(key))return cache.get(key);
 const base=dir==='u'?BACK:(dir==='l'||dir==='r')?SIDE:FRONT;let rows=base.slice();
 if(!seated)rows=rows.concat(LEGS[(dir==='l'||dir==='r'?'s':'f')+step]);
 const [h,H]=HAIR[o.c%HAIR.length],[s,S2]=SKIN[(o.c>>1)%SKIN.length],t=ROLE[o.role];
 const pal={h,H,s,S:S2,e:'#1b1c26',m:'#a8524a',t,T:shade(t,.74),p:'#3b4560',P:'#2c3448',k:'#1e1f27'};
 const c=spr(14,rows.length,()=>{rows.forEach((r,j)=>{for(let i=0;i<14;i++){let ch=r[i];if(ch==='.'){if(o.long&&dir!=='l'&&dir!=='r'&&j>=8&&j<=14&&(i===0||i===13))ch='H';else continue}const ii=dir==='l'?13-i:i;R(ii,j,1,1,pal[ch])}});},sel?'#ffffff':OL);
 cache.set(key,c);return c}

/* ================= floors & walls ================= */
function planks(x,y,w,h,C=['#8b5a3c','#82532f','#946342','#7d5032'],ln='#5a3620'){clip(x,y,w,h,()=>{for(let yy=y,row=0;yy<y+h;yy+=6,row++){let xx=x-((row*17)%40);while(xx<x+w){const L=28+(rnd()*36|0),c=pick(C);R(xx,yy,L,5,c);R(xx,yy,L,1,shade(c,1.1));R(xx,yy+5,L,1,ln);R(xx+L-1,yy,1,5,ln);if(rnd()<.25)R(xx+6+rnd()*(L-12),yy+2,2,1,shade(c,.75));xx+=L}}})}
function concrete(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#8f918d');for(let i=0;i<w*h/10;i++)R(x+rnd()*w,y+rnd()*h,1,1,pick(['#868884','#999b97','#80827e','#a3a5a1']));for(let i=0;i<6;i++){g.fillStyle='rgba(60,60,60,.07)';g.beginPath();g.ellipse(x+rnd()*w,y+rnd()*h,8+rnd()*14,4+rnd()*6,0,0,7);g.fill()}for(let xx=x+64;xx<x+w;xx+=64)R(xx,y,1,h,'#767874');for(let yy=y+64;yy<y+h;yy+=64)R(x,yy,w,1,'#767874')})}
function diamond(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#7b828a');for(let j=0;j<h;j+=8)for(let i=((j/8)%2)*4;i<w;i+=8){R(x+i,y+j+1,3,1,'#a4abb2');R(x+i+1,y+j+2,3,1,'#5c636b')}for(let xx=x+48;xx<x+w;xx+=48)R(xx,y,1,h,'#5c636b')})}
function whiteTile(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#b3b8b1');for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){const c=pick(['#e3e6e0','#dde0da','#e7e9e4']);R(x+i,y+j,15,15,c);R(x+i,y+j,15,1,'#f4f6f2');R(x+i,y+j,1,15,'#f0f2ee')}})}
function parquet(x,y,w,h){clip(x,y,w,h,()=>{for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){const v=((i+j)/16)%2;for(let k=0;k<4;k++){const c=pick(['#6a4433','#734a37','#5f3d2e']);v?R(x+i+k*4,y+j,4,16,c):R(x+i,y+j+k*4,16,4,c);v?R(x+i+k*4,y+j,1,16,'#4f3226'):R(x+i,y+j+k*4,16,1,'#4f3226')}}})}
function carpet(x,y,w,h,c){clip(x,y,w,h,()=>{R(x,y,w,h,c);for(let i=0;i<w*h/6;i++)R(x+rnd()*w,y+rnd()*h,1,1,pick([shade(c,1.08),shade(c,.92),shade(c,1.15)]))})}
function checker(x,y,w,h){clip(x,y,w,h,()=>{for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){const b=((i+j)/16)%2;R(x+i,y+j,16,16,b?'#2c2c32':'#e6e6e3');R(x+i,y+j,16,1,b?'#3a3a42':'#ffffff')}})}
function epoxy(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#3f454d');for(let i=0;i<w*h/7;i++)R(x+rnd()*w,y+rnd()*h,1,1,pick(['#48505a','#363b42','#525a64']));for(let yy=y+60;yy<y+h;yy+=70){R(x,yy,w,6,'#2e333a');R(x,yy,w,1,'#5a616b');for(let i=x+4;i<x+w;i+=10)R(i,yy+2,6,2,'#22262c')}})}
function raised(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#373e46');for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){R(x+i,y+j,15,15,'#59626d');R(x+i,y+j,15,1,'#6a737e');if((i/16+j/16)%3===0)for(let a=3;a<13;a+=3)for(let b=3;b<13;b+=3)R(x+i+a,y+j+b,1,1,'#3e454d')}})}
function vinyl(x,y,w,h){clip(x,y,w,h,()=>{for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){R(x+i,y+j,16,16,((i+j)/16)%2?'#3e434e':'#434957');R(x+i,y+j,16,1,'#4c5262')}})}
function cap(x,y,w,h){R(x,y,w,h,'#141622');R(x,y,w,1,'#2a2f42')}
function face(x,y,w,k){ // y = cap top; face from y+6 to y+34
 cap(x,y,w,6);const fy=y+6,fh=28;
 if(k==='ribbed'){R(x,fy,w,fh,'#47505e');for(let j=fy;j<fy+fh;j+=4){R(x,j,w,1,'#56606f');R(x,j+3,w,1,'#3c4450')}}
 else if(k==='brick'){R(x,fy,w,fh,'#5a2c24');for(let j=0;j<fh;j+=5)for(let i=((j/5)%2)*5;i<w;i+=10)R(x+i,fy+j,9,4,pick(['#8a4536','#7d3d30','#94503f','#80402f']))}
 else if(k==='mint'){R(x,fy,w,fh,'#86b2a8');for(let j=0;j<fh;j+=7)for(let i=0;i<w;i+=7){R(x+i,fy+j,6,6,pick(['#a6d0c6','#a0cbc0','#acd5cb']));R(x+i,fy+j,6,1,'#c4e6dd')}}
 else if(k==='stripe'){R(x,fy,w,fh,'#2b3a55');for(let i=0;i<w;i+=8)R(x+i,fy,3,fh-10,'#33456a');R(x,fy+fh-10,w,10,'#5a3a2a');R(x,fy+fh-10,w,1,'#8a5a3a');for(let i=0;i<w;i+=16)R(x+i,fy+fh-8,1,7,'#4a2e22')}
 else if(k==='navy'){R(x,fy,w,fh,'#2b3a55');R(x,fy,w,3,'#24314a');for(let i=0;i<w*fh/20;i++)R(x+rnd()*w,fy+rnd()*fh,1,1,'#30405e')}
 else if(k==='panel'){R(x,fy,w,fh,'#4a3020');for(let i=0;i<w;i+=20){R(x+i,fy,1,fh,'#3a2416');R(x+i+3,fy+3,14,fh-8,'#553826');R(x+i+3,fy+3,14,1,'#6b4a32')}}
 else if(k==='conduit'){R(x,fy,w,fh,'#30364a');R(x,fy+6,w,3,'#4a5168');R(x,fy+6,w,1,'#646c86');R(x,fy+14,w,2,'#3f465c');for(let i=x+12;i<x+w;i+=40)R(i,fy+4,6,7,'#565e78')}
 else if(k==='steel'){R(x,fy,w,fh,'#3a4250');for(let i=x+8;i<x+w;i+=34){R(i,fy+6,20,12,'#2a303c');for(let j=0;j<12;j+=2)R(i+1,fy+6+j,18,1,'#4a5262')}}
 else if(k==='subway'){R(x,fy,w,fh,'#c9ccc6');for(let j=0;j<fh-3;j+=4)for(let i=((j/4)%2)*4;i<w;i+=8){R(x+i,fy+j,7,3,'#eef0ec');R(x+i,fy+j,7,1,'#ffffff')}}
 else if(k[0]==='#'){R(x,fy,w,fh,k);R(x,fy,w,2,shade(k,1.12));R(x,fy+fh-9,w,6,shade(k,.78));R(x,fy+fh-9,w,1,shade(k,1.05))}
 R(x,fy+fh-3,w,3,'#1a1f2c');R(x,fy+fh-3,w,1,'#30364a');R(x,fy,w,1,'rgba(0,0,0,.3)');
}
function vwall(x,y,h){R(x,y,10,h,'#141622');R(x+8,y,1,h,'#262b3d');R(x+1,y,1,h,'#20253a')}

/* ================= world ================= */
const world=document.createElement('canvas');world.width=WW;world.height=WH;
const props=[],wins=[],screens=[],leds=[],lamps=[];
function put(img,x,y,o={}){const p={img,x,y,base:o.base??y+img.h,scr:o.scr||[],leds:o.leds||[],hide:o.hide};props.push(p);return p}
function wallPut(img,x,y){g.drawImage(img,x-1,y-1)}
function scr(x,y,w,h,k){return[x,y,w,h,k]}
function deskSet(x,y,kind,o={}){ // kind: crt|flat|back
 put(S.desk(o.w||48,o.top),x,y,{base:y+28});
 const w=o.w||48,cx=x+w/2;
 if(kind==='crt')put(S.crt,cx-10,y-12,{base:y+28.4,scr:[[cx-7,y-10,13,10,o.k||'code']],leds:[]});
 if(kind==='flat')put(S.flat,cx-12,y-10,{base:y+28.4,scr:[[cx-10,y-8,20,10,o.k||'code']]});
 if(kind==='back')put(S.monBack,cx-10,y+1,{base:y+28.4});
 if(kind==='dual'){put(S.flatS,cx-19,y-8,{base:y+28.4,scr:[[cx-17,y-6,14,7,o.k||'code']]});put(S.flatS,cx+1,y-8,{base:y+28.4,scr:[[cx+3,y-6,14,7,o.k2||'code2']]})}
 if(kind==='back2'){put(S.monBack,cx-21,y+1,{base:y+28.4});put(S.monBack,cx+1,y+1,{base:y+28.4})}
 if(!kind.startsWith('back'))put(S.chair(o.chair),cx-7,y+30,{base:y+44});else put(S.chair(o.chair),cx-7,y-4,{base:y+9});
 if(o.plant)put(S.plant('#e8e2d4'),x+w-14,y-22,{base:y+28.3});
}

/* ---------- pixel font + software-office sprites ---------- */
const FONT={P:'111101111100100',R:'110101110101101',O:'111101101101111',C:'111100100100111',T:'111010010010010',S:'111100111001111',H:'101101111101101',I:'111010010010111',A:'010101111101101',E:'111100110100111',L:'100100100100111',D:'110101101101110',Q:'111101101111001',V:'101101101101010',N:'110101101101101',K:'101110100110101',G:'111100101101111',U:'101101101101111',B:'110101110101110',F:'111100110100100',M:'101111111101101',Y:'101101010010010',W:'101101111111101','!':'010010010000010',' ':'000000000000000','1':'010110010010111','2':'111001111100111','3':'111001111001111'};
function text(x,y,str,c,s=1){let cx=x;for(const ch of str){const f=FONT[ch]||FONT[' '];for(let j=0;j<5;j++)for(let i=0;i<3;i++)if(f[j*3+i]==='1')R(cx+i*s,y+j*s,s,s,c);cx+=4*s}}
const tw=(str,s=1)=>str.length*4*s-s;
function carpetTiles(x,y,w,h,c){clip(x,y,w,h,()=>{for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){const v=((i+j)/16)%2,b=shade(c,1+(rnd()-.5)*.08);R(x+i,y+j,16,16,b);for(let k=1;k<16;k+=3)v?R(x+i+k,y+j,1,16,shade(b,.93)):R(x+i,y+j+k,16,1,shade(b,.93));R(x+i,y+j,16,1,shade(b,.85));R(x+i,y+j,1,16,shade(b,.85))}})}
S.flatS=spr(18,14,()=>{R(0,0,18,11,'#24272f');R(0,0,18,1,'#3c4150');R(2,2,14,7,'#1a2a3a');R(8,11,2,2,'#3a3f4c');R(5,13,8,1,'#2e323c')});
S.mug=spr(4,4,()=>{R(0,0,3,4,'#eeeae0');R(3,1,1,2,'#eeeae0');R(0,0,3,1,'#ffffff')});
S.duck=spr(5,4,()=>{R(1,0,3,2,'#f2d23a');R(0,2,5,2,'#f2d23a');R(4,1,1,1,'#e88a2a')});
S.tvS=(w,h)=>spr(w,h,()=>{R(0,0,w,h,'#14161c');R(0,0,w,1,'#3a3f4c');R(2,2,w-4,h-4,'#0f1a20')});
S.kanban=spr(90,24,()=>{R(0,0,90,24,'#7d8394');R(1,1,88,22,'#f3f4f1');const H=['#c05050','#e8a040','#3f9a5a'];for(let c=0;c<3;c++){const x=2+c*29;R(x,2,27,3,H[c]);if(c)R(x-1,2,1,20,'#c9ccd2');for(let r=0;r<3;r++)for(let k=0;k<2;k++)if(r<3-c||k===0){R(x+2+k*13,7+r*5,11,4,pick(['#f4d56b','#f0b6a0','#a7d1c6','#cfe0f5','#e0c8f0']));R(x+3+k*13,8+r*5,7,1,'rgba(0,0,0,.25)')}}});
S.logo=spr(68,20,()=>{R(0,0,68,20,'#1a1d28');R(0,0,68,1,'#3a3f52');text(7,5,'PROCTOR','#ffb35a',2);R(4,16,60,1,'#2a2f42')});
S.shipIt=spr(40,22,()=>{R(0,0,40,22,'#22283a');text(5,3,'SHIP IT!','#e8c040');R(16,12,8,6,'#e9ecef');R(18,10,4,2,'#e9ecef');R(17,18,2,3,'#e8803a');R(21,18,2,3,'#e8803a');R(19,13,2,2,'#3f7fc0')});
S.bugPoster=spr(24,22,()=>{R(0,0,24,22,'#f3f1e6');R(0,0,24,7,'#c05050');text(9,1,'QA','#ffffff');R(8,11,8,8,'#c05050');R(9,12,2,2,'#e88080');R(10,9,4,2,'#2a2d38');for(const yy of [12,15,18]){R(5,yy,3,1,'#2a2d38');R(16,yy,3,1,'#2a2d38')}R(11,11,2,8,'#7a2a2a')});
S.chalk=spr(32,20,()=>{R(0,0,32,20,'#6b4a32');R(1,1,30,18,'#24302a');text(6,3,'LUNCH','#eef0ec');R(4,11,22,1,'#9ab0a0');R(4,14,16,1,'#9ab0a0')});
S.traffic=spr(8,24,()=>{R(0,0,8,24,'#24272f');R(0,0,8,1,'#3a3f4c');for(let i=0;i<3;i++)R(1,2+i*7,6,6,'#14161c')});
S.testBench=w=>spr(w,26,()=>{R(0,0,w,12,'#eef0ec');R(0,0,w,2,'#ffffff');R(0,12,w,10,'#b9c0c4');R(0,12,w,1,'#8e959a');R(2,22,3,4,'#6b7280');R(w-5,22,3,4,'#6b7280');R(w-20,4,5,7,'#2a2d36');R(w-19,5,3,5,'#3f7fc0');R(w-12,3,5,8,'#2a2d36');R(w-11,4,3,6,'#6fd06a');for(let i=0;i<14;i++)R(w-28+i,10+((i/3|0)%2),1,1,'#3a3f4a')});
S.laptop=spr(16,12,()=>{R(1,0,14,8,'#3a3f4c');R(2,1,12,6,'#0f1a20');R(0,8,16,4,'#b9c0c8');R(0,8,16,1,'#dfe4ea');R(3,9,10,2,'#8e96a0')});
S.laptopB=spr(16,10,()=>{R(1,0,14,7,'#b9c0c8');R(1,0,14,1,'#dfe4ea');R(7,3,2,2,'#eef2f6');R(0,7,16,3,'#8e96a0')});
S.carry=spr(9,6,()=>{R(0,0,9,6,'#b9c0c8');R(0,0,9,1,'#dfe4ea');R(4,2,1,1,'#ffffff')});
S.chargeCart=spr(30,26,()=>{R(0,0,30,18,'#5a606c');R(0,0,30,2,'#7a8090');for(let i=0;i<6;i++){R(3+i*4.4,3,3,9,'#24272f');R(3+i*4.4,4,3,6,i%2?'#3f7fc0':'#2a4a6a');R(4+i*4.4,13,1,1,i%3?'#5fe07a':'#e8c040')}R(2,18,4,6,'#2a2d36');R(24,18,4,6,'#2a2d36')});
S.confTable=w=>spr(w,34,()=>{const c='#b8885a';R(0,0,w,18,c);R(0,0,w,2,shade(c,1.2));for(let i=8;i<w-8;i+=22)R(i,8,14,1,shade(c,.88));R(0,18,w,6,shade(c,.7));R(10,24,6,10,'#3a3f4a');R(w-16,24,6,10,'#3a3f4a');R(w/2-6,7,12,4,'#3a3f4a');R(w/2-5,8,2,1,'#5fe07a');R(20,6,10,7,'#f2eee4');R(21,8,7,1,'#a39e90');R(w-44,5,4,4,'#eeeae0');R(w-30,6,10,7,'#f2eee4');R(w-29,8,7,1,'#a39e90')});
S.sideTable=spr(40,26,()=>{R(0,0,40,10,'#8a5a36');R(0,0,40,2,'#a8744a');R(0,10,40,14,'#6b4428');R(2,12,17,10,'#7a5236');R(21,12,17,10,'#7a5236');R(9,16,2,2,'#d9b23d');R(28,16,2,2,'#d9b23d');R(5,0,5,8,'#cfe8f0');R(6,-0,3,1,'#9aaab0');R(14,4,3,3,'#eeeae0');R(19,4,3,3,'#eeeae0');R(28,2,8,6,'#2f6b3f');R(29,1,6,2,'#5fae6f')});
S.filing=spr(18,32,()=>{R(0,0,18,32,'#8a929e');R(0,0,18,2,'#aab2be');for(let r=0;r<3;r++){R(2,4+r*9,14,7,'#7a828e');R(7,6+r*9,4,1,'#d8dce2')}});
S.printer=spr(26,22,()=>{R(0,4,26,14,'#d8dce2');R(0,4,26,2,'#f2f4f6');R(3,0,20,5,'#b9c0c8');R(5,0,16,2,'#f2eee4');R(4,10,18,3,'#3a3f4a');R(5,13,16,2,'#f2eee4');R(20,7,3,2,'#5fe07a');R(0,18,26,4,'#8e96a0')});
S.barTable=spr(36,26,()=>{R(0,0,36,10,'#c8955e');R(0,0,36,2,'#e2b07a');R(0,10,36,3,'#8a5a36');R(16,13,4,11,'#3a3f4a');R(10,24,16,2,'#3a3f4a');R(6,3,4,4,'#eeeae0');R(24,3,6,5,'#e05a4a')});
S.barStool=spr(10,16,()=>{R(0,0,10,4,'#d9783a');R(0,0,10,1,'#f0a060');R(4,4,2,10,'#7a8090');R(1,14,8,2,'#3a3f4a')});
S.micro=spr(20,12,()=>{R(0,0,20,12,'#dfe3e6');R(0,0,20,1,'#ffffff');R(2,2,12,8,'#2a2d36');R(3,3,6,2,'#4a505c');R(16,3,2,6,'#8e959a')});
S.pingpong=spr(76,40,()=>{R(0,0,76,28,'#2f7a4f');R(0,0,76,2,'#4fa06f');R(1,1,74,1,'#ffffff');R(1,26,74,1,'#ffffff');R(1,1,1,26,'#ffffff');R(74,1,1,26,'#ffffff');R(2,13,72,1,'#cfe8d8');R(0,28,76,4,'#1f5a37');R(4,32,4,8,'#3a3f4a');R(68,32,4,8,'#3a3f4a');R(34,32,8,8,'#3a3f4a');R(37,0,2,28,'#e9ecef');R(36,0,4,2,'#5a606c');R(36,26,4,2,'#5a606c')});
S.beanbag=c=>spr(24,18,()=>{g.fillStyle=shade(c,.8);g.beginPath();g.ellipse(12,11,12,7,0,0,7);g.fill();g.fillStyle=c;g.beginPath();g.ellipse(11,8,10,7,0,0,7);g.fill();g.fillStyle=shade(c,1.2);g.beginPath();g.ellipse(9,6,5,3,0,0,7);g.fill()});
S.booth=spr(30,54,()=>{R(0,0,30,54,'#2a2f3a');R(0,0,30,3,'#4a5060');R(3,5,24,44,'#1a1f28');R(4,6,22,42,'#33506a');R(6,20,18,3,'#8a5a36');R(10,30,10,3,'#d9783a');R(14,33,2,10,'#7a8090');R(6,8,2,30,'#6a8aa6');R(10,8,1,16,'#55738e');R(23,26,2,6,'#cfd3dc');R(0,49,30,5,'#1a1d24');R(12,1,6,1,'#f4e07a')});
S.beacon=spr(8,7,()=>{R(1,0,6,5,'#c04040');R(2,0,3,1,'#f08080');R(0,5,8,2,'#3a3f4a')});
S.hallBench=spr(50,16,()=>{R(0,0,50,6,'#c8955e');R(0,0,50,1,'#e2b07a');R(0,6,50,3,'#8a5a36');R(3,9,3,7,'#3a3f4a');R(44,9,3,7,'#3a3f4a')});

const ROOMS=[
 {id:'ops',n:'01',name:'Release ops',c:'#c75454',x:10,y:34,w:176,h:212},
 {id:'eng',n:'02',name:'Engineering',c:'#d9783a',x:196,y:34,w:320,h:212},
 {id:'qa',n:'03',name:'QA lab',c:'#3f9a8c',x:526,y:34,w:190,h:212},
 {id:'review',n:'04',name:'Code review',c:'#d4a83a',x:726,y:34,w:224,h:212},
 {id:'kitchen',n:'··',name:'Kitchen · queue',c:'#9aa3b5',x:10,y:340,w:176,h:208},
 {id:'library',n:'R',name:'Research library',c:'#7f6cc0',x:196,y:340,w:320,h:208},
 {id:'break',n:'··',name:'Break room',c:'#9aa3b5',x:526,y:340,w:190,h:208},
 {id:'server',n:'∞',name:'Server room',c:'#6f9fd8',x:726,y:340,w:224,h:208},
 {id:'hall',n:'',name:'Hallway',c:'#e2b23c',x:10,y:254,w:940,h:52,hidden:1}];
const DOORS=[[110,148],[300,344],[536,580],[812,856]];
function build(){
 g=world.getContext('2d');seed=11;R(0,0,WW,WH,'#0b0c10');
 // floors
 concrete(10,34,176,212);carpetTiles(196,34,320,212,'#4b5263');whiteTile(526,34,190,212);carpetTiles(726,34,224,212,'#2c3756');
 planks(10,254,940,52,['#c49a6c','#b98f62','#cfa576','#b48a5e'],'#8a6440');
 checker(10,340,176,64);carpet(10,404,176,144,'#3d6aa0');
 planks(196,340,320,208);carpetTiles(526,340,190,208,'#6a5644');raised(726,340,224,208);
 g.drawImage(S.rug(900,20,'#34456a','#25324e'),30,271);
 // walls
 face(10,0,176,'#2f4a5a');face(196,0,320,'brick');face(526,0,190,'mint');face(726,0,224,'stripe');
 face(10,306,176,'subway');face(196,306,320,'panel');face(526,306,190,'#8a6a2a');face(726,306,224,'steel');
 for(const[a,b]of DOORS){const w=b-a;R(a,306,w,34,'#0d0f15');planks(a+3,326,w-6,14,['#c49a6c','#b98f62','#cfa576'],'#8a6440');R(a+3,326,w-6,3,'rgba(0,0,0,.45)');R(a,306,3,34,'#8a8f9c');R(a+1,306,1,34,'#b4b9c4');R(b-3,306,3,34,'#6a6f7c');R(a,306,w,4,'#8a8f9c');R(a,306,w,1,'#b4b9c4');R(a+3,310,6,20,'#5a4a3a');R(a+4,311,4,18,'#7a6248');R(a+7,320,1,2,'#d9b23d');R(a,338,w,2,'#5a5f6c')}
 const segs=[[10,120,'w'],[120,164,'-'],[164,232,'w'],[232,492,'-'],[492,536,'w'],[536,592,'g'],[592,648,'-'],[648,706,'g'],[706,736,'w'],[736,846,'g'],[846,884,'-'],[884,940,'g'],[940,950,'w']];
 for(const[a,b,t]of segs){if(t==='w')cap(a,246,b-a,8);else if(t==='g'){R(a,246,b-a,8,'rgba(160,215,235,.32)');R(a,246,b-a,1,'#e6f6fc');R(a,249,b-a,2,'rgba(255,255,255,.3)');R(a,253,b-a,1,'#2a3a48');for(let i=a;i<b;i+=28)R(i,246,2,8,'#5a6a78');R(b-2,246,2,8,'#5a6a78')}else{R(a,246,2,8,'#5a6a78');R(b-2,246,2,8,'#5a6a78')}}
 vwall(0,0,WH);vwall(950,0,WH);for(const x of [186,516,716]){vwall(x,0,254);vwall(x,306,250)}cap(0,548,WW,8);
 // wall decor: top row
 const tvS=S.tvS(44,22);[['graph',0],['status',1],['ci',2]].forEach(([k,i])=>{const x=18+i*48;wallPut(tvS,x,7);screens.push([x+2,9,40,18,k])});wallPut(S.clock,164,12);
 wallPut(S.kanban,204,7);wallPut(S.window(50,20),302,9);wins.push([304,11,46,16]);wallPut(S.logo,360,8);lamps.push([394,18]);wallPut(S.whiteboard,432,8);wallPut(S.extinguisher,505,16);
 wallPut(S.tvS(56,22),534,7);screens.push([536,9,52,18,'ci']);wallPut(S.bugPoster,618,8);wallPut(S.window(46,20),650,9);wins.push([652,11,42,16]);
 wallPut(S.frame(18,16,'port'),736,9);wallPut(S.tv,762,7);screens.push([765,10,104,18,'diff']);wallPut(S.frame(22,16,'land'),886,9);wallPut(S.hang,920,4);
 // wall decor: bottom row
 wallPut(S.chalk,152,312);
 wallPut(S.wallShelf(56),204,312);wallPut(S.frame(22,16,'land'),268,314);wallPut(S.whiteboard,352,312);wallPut(S.hang,430,308);wallPut(S.clock,488,316);
 wallPut(S.shipIt,590,312);wallPut(S.tvS(40,22),640,311);screens.push([642,313,36,18,'game']);wallPut(S.frame(16,16,'port'),690,314);
 R(740,318,26,12,'#e2b23c');R(742,320,22,8,'#22252c');R(744,322,18,1,'#e2b23c');R(744,325,12,1,'#e2b23c');
 // queue spots by the coffee machine
 [392,420,448,476,504,532].forEach((y,i)=>{R(26,y-4,16,8,'#e2b23c');R(27,y-3,14,6,'#2a3a55');text(33,y-3,String(i+1),'#e2b23c')});
 // ===== Release ops =====
 put(S.filing,16,40);put(S.filing,36,40);
 deskSet(40,90,'back2',{w:56,chair:'#c75454'});deskSet(110,90,'back',{chair:'#c75454'});
 put(S.beacon,146,84,{base:118.5,leds:[[149,85,0,'#ff6a6a',2]]});put(S.mug,118,93,{base:118.3});
 put(S.plant(),156,36,{base:72});put(S.printer,156,170);put(S.barTable,40,176,{base:202});put(S.barStool,34,198);put(S.barStool,66,198);
 put(S.plant(),16,206,{base:242});put(S.trash,172,226);
 // ===== Engineering =====
 for(const px of [214,334]){deskSet(px,70,'back2');deskSet(px+50,70,'back2');deskSet(px,114,'dual');deskSet(px+50,114,'dual',{k:'code2',k2:'diff'});
  put(S.mug,px+4,73,{base:98.3});put(S.duck,px+90,117,{base:142.3});put(S.mug,px+6,117,{base:142.3})}
 put(S.rollBoard,214,182);put(S.desk(44),270,202,{base:230});put(S.monBack,282,203,{base:230.4});
 put(S.couchF(48,'#3e5a7a'),410,204);put(S.beanbag('#c75454'),462,170);put(S.cooler,500,104);put(S.plant(),486,210,{base:246});
 // ===== QA lab =====
 put(S.testBench(80),532,46,{base:72});put(S.laptop,540,40,{base:72.3,scr:[[542,41,12,6,'code']]});put(S.laptop,560,40,{base:72.3,scr:[[562,41,12,6,'device']]});
 put(S.testBench(80),622,46,{base:72});put(S.laptop,630,40,{base:72.3,scr:[[632,41,12,6,'ci']]});put(S.laptop,650,40,{base:72.3,scr:[[652,41,12,6,'phone']]});
 put(S.traffic,600,8,{base:8,leds:[[602,10,.1,'#ff5a5a',4],[602,17,.45,'#ffd34a',4],[602,24,.8,'#5fe07a',4]]});
 for(const x of [548,620])put(S.stand,x,118,{scr:[[x+3,121,16,11,'device'],[x+24,123,7,11,'phone'],[x+37,127,6,8,'phone']]});
 put(S.chargeCart,678,138);put(S.plant('#e8e2d4'),688,206,{base:242});put(S.trash,534,226);
 // ===== Code review (glass room) =====
 put(S.confTable(150),762,112,{base:146});
 for(const cx of [790,870,900])put(S.chair('#3a4a6a'),cx-7,108,{base:121});put(S.chair('#3a4a6a'),823,108,{base:121});
 put(S.laptopB,822,114,{base:146.5});for(const cx of [790,830,870])put(S.chair('#3a4a6a'),cx-7,150,{base:164});
 put(S.sideTable,898,198);put(S.plant(),736,40,{base:72});put(S.plant(),924,40,{base:72});put(S.plant(),736,204,{base:240});
 // ===== Hallway =====
 put(S.plant(),888,258,{base:294});put(S.hallBench,40,290,{base:306});put(S.plant(),918,258,{base:294});put(S.cooler,96,262,{base:294});
 // ===== Kitchen · queue =====
 put(S.kitchen,20,342,{base:370});put(S.coffee,24,322,{base:370.5});put(S.micro,52,332,{base:370.6});put(S.fridge,80,332,{base:372});
 put(S.barTable,72,394,{base:418});put(S.barStool,68,418);put(S.barStool,98,418);put(S.arcade,160,384);
 put(S.couchF(48),96,456);put(S.coffeeTable,106,486,{base:506});put(S.couchB(48),96,516);put(S.plant(),152,448,{base:484});put(S.cooler,164,500);
 // ===== Research library =====
 put(S.rug(150,64,'#2f6b3f','#1f4a2a'),300,410,{base:0});
 put(S.bookcase(62),206,350);put(S.bookcase(62),206,404);put(S.bookcase(62),206,458);
 put(S.readTable,312,434,{base:462});for(const cx of [330,372,414]){put(S.woodChair,cx,418,{base:436});put(S.woodChair,cx+16,462,{base:480})}
 put(S.armchair,450,372);put(S.floorLamp,480,358,{base:402});lamps.push([487,362]);put(S.globe,452,420);put(S.plant(),488,500);put(S.plant(),380,344,{base:380});put(S.beanbag('#7f6cc0'),280,508);
 lamps.push([333,436],[375,436],[417,436]);
 // ===== Break room =====
 put(S.arcade,600,346,{base:382});put(S.pingpong,584,410,{base:450});put(S.beanbag('#d9783a'),540,494);put(S.beanbag('#3f7fc0'),568,508);
 put(S.booth,682,346);put(S.booth,682,470);put(S.plant(),630,500,{base:536});
 // ===== Server room =====
 for(let r=0;r<2;r++)for(let c=0;c<8;c++){const x=736+c*26,y=354+r*74;const L=[];for(let k=0;k<8;k++)L.push([x+5+((k*7)%10),y+7+k*4.8,rnd(),k%5===0?'#e8c040':'#5fe07a']);put(S.rack,x,y,{leds:L})}
 for(let i=736;i<944;i+=8){R(i,412,4,3,'#e2b23c');R(i+4,412,4,3,'#22252c')}
 put(S.console,748,492,{scr:[[753,493,30,9,'status']]});put(S.ac,900,500);put(S.trash,800,524);
}
const SKY={day:['#78b8e8','#cde8f8'],dusk:['#d9784e','#f2be78'],night:['#0b1430','#1a2650']};
function drawSky(x,y,w,h){const[a,b]=SKY[tod],gr=G.createLinearGradient(0,y,0,y+h);gr.addColorStop(0,a);gr.addColorStop(1,b);G.fillStyle=gr;G.fillRect(x,y,w,h);g=G;if(tod==='night'){for(let i=0;i<6;i++)R(x+((i*37+x)%w),y+((i*23)%h),1,1,Math.sin(T*2+i)>.3?'#fff':'#7d88b8');R(x+w-10,y+3,4,4,'#f2ecd0')}else{const cx=x+((T*4+x)%(w+16))-12;R(cx,y+4,10,3,'rgba(255,255,255,.85)');R(cx+3,y+2,5,2,'rgba(255,255,255,.85)')}if(tod!=='night')R(x+4,y+h-5,w-8,5,'rgba(90,140,90,.6)')}
function drawScreen([x,y,w,h,k],i){g=G;R(x,y,w,h,'#0e1a22');const t=anim?T:0;
 if(k==='code'||k==='code2'){for(let r=1;r<h-1;r+=2){const L=((Math.sin(i*3.1+r*1.7+((t*1.4)|0))+1.4)*w/3.2)|0;R(x+1+(r%4===1?2:0),y+r,Math.min(L,w-3),1,r%6===1?'#e8c070':k==='code2'?'#9fd0ff':'#7fd3c6')}if(((t*2)|0)%2)R(x+3,y+h-3,2,1,'#fff')}
 else if(k==='list'){for(let r=1;r<h-1;r+=2)R(x+1,y+r,w-2,1,(r+((t*2)|0))%5?'#9bb3c9':'#f0b46a')}
 else if(k==='diff'){for(let r=1;r<h-1;r++){const c=(r+((t*.7)|0))%4===0?'#2f6a3f':(r+((t*.7)|0))%7===0?'#6a2f2f':'#15232b';R(x+1,y+r,w-2,1,c);R(x+3,y+r,((Math.sin(r*2.3)+1.3)*w/4)|0,1,c==='#15232b'?'#3a5260':shade(c,1.6))}R(x+w-28,y+1,26,3,'#d4a83a')}
 else if(k==='scope'){for(let c=0;c<w;c++)R(x+c,y+h/2+Math.sin(c*.7+t*6)*h*.35,1,1,'#9ff08a')}
 else if(k==='device'){const ph=((t*.6+i*.37)|0)%4;R(x,y,w,2,['#4f7fc0','#c05050','#3f8f6a','#c09a40'][ph]);R(x+1,y+4,w-2,1,'#cfd6dc');R(x+1,y+6,(w-2)*.6,1,'#cfd6dc');R(x+1,y+8,(w-2)*.4,1,'#cfd6dc');if(ph===2)R(x+w-4,y+h-3,3,2,'#7fe07f')}
 else if(k==='phone'){const ph=((t*.8+i*.53)|0)%3;R(x,y,w,h,['#1a2a3a','#2a1a3a','#1a3a2a'][ph]);R(x+1,y+2,w-2,1,'#cfd6dc');R(x+1,y+4,w-3,1,'#cfd6dc');R(x+2,y+h-2,w-4,1,'#7fd3c6')}
 else if(k==='graph'){for(let c=1;c<w-1;c++){const v=Math.sin(c/5+t*1.2)*.3+Math.sin(c/2.1+i)*.12;R(x+c,y+h/2-v*h,1,1,'#7fd3c6')}R(x+2,y+2,8,2,'#e8c070')}
 else if(k==='ci'){const n=Math.floor((w-2)/7);for(let r=0;r<3;r++)for(let c=0;c<n;c++){const run=r===0&&c===((t*1.5|0)%n);const col=run?(((t*4)|0)%2?'#e8c040':'#6a5a20'):((c*7+r*3+i)%9===0?'#c05050':'#3f9a5a');R(x+1+c*7,y+2+r*5,6,3,col)}}
 else if(k==='game'){const bx=x+2+((t*14)%(w-6)),by=y+2+Math.abs(Math.sin(t*2.3))*(h-6);R(x+1,y+h/2-3,1,6,'#e9ecef');R(x+w-2,y+h/2-2,1,6,'#e9ecef');R(bx,by,2,2,'#ffd34a');R(x+w/2,y+1,1,h-2,'#3a4a5a')}
 else if(k==='status'){R(x+2,y+2,3,3,Math.sin(t*3)>0?'#5fe07a':'#2a5a33');R(x+7,y+3,16,1,'#cfd6dc');R(x+7,y+5,10,1,'#7fd3c6')}}
const catState={x:50,y:480,i:0,nap:0,pts:[[84,500],[84,540],[150,540],[150,500],[84,500]]};
function stepCat(dt){const c=catState;if(c.nap>0){c.nap-=dt;return}const[tx2,ty2]=c.pts[c.i],dx=tx2-c.x,dy=ty2-c.y,d=Math.hypot(dx,dy);if(d<1){c.i=(c.i+1)%c.pts.length;if(c.i===0)c.nap=7}else{c.x+=dx/d*dt*16;c.y+=dy/d*dt*16}}

/* ---------- plugin renderer ---------- */
const players=[{c:7,role:'idle',bx:572,x:572,y:440,dir:'r',pp:1},{c:20,role:'idle',bx:670,x:670,y:440,dir:'l',pp:-1,long:1}];
function bake(){
  build();
  g=world.getContext('2d');
  for(const p of props.slice().sort((a,b)=>a.base-b.base)) g.drawImage(p.img,p.x-1,p.y-1);
}
let baked=false;
function draw(ctx,t,period,animate,dt){
  if(!baked){bake();baked=true}
  G=ctx;T=t;tod=period==='dawn'?'dusk':period;anim=animate;g=G;
  try {
  G.setTransform(1,0,0,1,0,0);G.imageSmoothingEnabled=false;
  G.drawImage(world,0,0);
  for(const w of wins){const[x,y,ww,hh]=w;drawSky(x,y,ww/2-1,hh/2-1);drawSky(x+ww/2+1,y,ww/2-1,hh/2-1);drawSky(x,y+hh/2+1,ww/2-1,hh/2-1);drawSky(x+ww/2+1,y+hh/2+1,ww/2-1,hh/2-1)}
  screens.forEach(drawScreen);
  for(const p of props){p.scr.forEach((sc,i)=>drawScreen(sc,i+p.x));for(const[x,y,ph,c,sz]of p.leds){g=G;const on=!anim||(sz?Math.sin(T*1.6+ph*6)>-.2:Math.sin(T*4+ph*20)>-.1);R(x,y,sz||2,sz||1,on?(c||'#5fe07a'):(sz?'#2a2d36':'#24352a'))}}
  // decorative break-room players and cat (not jobs)
  if(anim)stepCat(dt||0);
  const c=catState;G.drawImage(S.cat[c.nap>0||!anim?2:(((T*8)|0)%2)],Math.round(c.x)-8,Math.round(c.y)-10);
  for(const p of players){if(anim)p.x=p.bx+Math.sin(T*2.6+(p.pp>0?0:Math.PI))*2;const img=charSprite(p,p.dir,0,false,false),x=Math.round(p.x-8),y=Math.round(p.y-img.h);g=G;R(p.x-6,p.y-1,13,3,'rgba(0,0,0,.25)');G.drawImage(img,x-1,y-1);R(p.x+(p.pp>0?6:-9),y+13,4,4,'#c04040');R(p.x+(p.pp>0?7:-8),y+17,2,3,'#7a5236')}
  {const u=anim?(T*1.3)%2:.5,f=u<1?u:2-u,bx=592+f*60,arc=Math.sin(Math.PI*(u%1));g=G;R(bx,424,3,2,'rgba(0,0,0,.3)');R(bx,419-arc*12,2,2,'#ffffff')}
  if(tod!=='day'){
    G.fillStyle=tod==='night'?'rgba(10,16,44,.58)':'rgba(140,70,40,.18)';G.fillRect(0,0,WW,WH);
    G.globalCompositeOperation='lighter';const k=tod==='night'?1:.45;
    const glow=(x,y,r,col)=>{const gr=G.createRadialGradient(x,y,0,x,y,r);gr.addColorStop(0,col);gr.addColorStop(1,'rgba(0,0,0,0)');G.fillStyle=gr;G.fillRect(x-r,y-r,2*r,2*r)};
    for(const p of props)for(const s of p.scr)glow(s[0]+s[2]/2,s[1]+s[3]/2,Math.max(22,s[2]*1.8),`rgba(110,200,215,${.38*k})`);
    for(const s of screens)glow(s[0]+s[2]/2,s[1]+s[3],50,`rgba(90,190,160,${.15*k})`);
    for(const[x,y]of lamps)glow(x,y,34,`rgba(255,196,110,${.5*k})`);
    G.globalCompositeOperation='source-over';
  }
  } finally { G=null; g=null; }
}
return {W:WW,H:WH,draw};

})();
