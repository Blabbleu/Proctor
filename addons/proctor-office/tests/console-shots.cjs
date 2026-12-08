// Synthetic, offline visual matrix. NODE_PATH and CHROME point to installed QA tools.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const fixture = require('./fixtures/console-rich.json');
const root = path.resolve(__dirname, '..');
const output = path.join(root, 'qa/console');
const active = ['preparing','implementing','validating','repairing','publishing'];
async function main() {
  const built = await require('esbuild').build({stdin:{contents:`import plugin from ${JSON.stringify(path.join(root,'desktop/plugin.js'))}; import React from 'react'; import {createRoot} from 'react-dom/client'; import {QueryClientProvider,QueryClient} from '@tanstack/react-query'; const regs=[]; plugin.register({register:r=>regs.push(r),rest:(p,o)=>window.read(p,o),i18n:{register(){},t:k=>k}}); createRoot(document.querySelector('main')).render(React.createElement(QueryClientProvider,{client:new QueryClient()},regs.find(r=>r.area==='route').render()));`,resolveDir:__dirname},nodePaths:(process.env.NODE_PATH||path.join(root,'node_modules')).split(path.delimiter),plugins:[{name:'sdk',setup(b){b.onResolve({filter:/^@hermes\/plugin-sdk$/},()=>({path:'sdk',namespace:'sdk'}));b.onLoad({filter:/.*/,namespace:'sdk'},()=>({resolveDir:__dirname,contents:`import React from 'react'; export {useQuery} from '@tanstack/react-query'; export const Button=p=>React.createElement('button',p); export const ROUTES_AREA='route',SIDEBAR_NAV_AREA='nav',PALETTE_AREA='palette',useValue=a=>a.get(),host={state:{profile:{get:()=> 'default'},connectionId:{get:()=> 'local'}},navigate(){}};`}));}}],bundle:true,write:false,logLevel:'silent'});
  fs.mkdirSync(output,{recursive:true});
  const browser = await chromium.launch({executablePath:process.env.CHROME,args:['--no-sandbox']});
  let count=0;
  try {
    for(const [width,height] of [[390,844],[930,790],[1440,900],[1780,1000]]) for(const theme of ['dark','light']) {
      const page=await browser.newPage({viewport:{width,height}}), errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.exposeFunction('read',(p)=>{
        const u=new URL(p,'http://fixture');
        if(u.pathname==='/console')return {instance:width===390&&theme==='light'?{...fixture.instance,status:'stored'}:fixture.instance,controls:true,ticket:'synthetic',observed_at:1796700000,projects:[...fixture.projects,{id:'ledger-only',name:'Ledger fixture',registered:false,total:0,states:{}}],states:Object.fromEntries([...new Set(fixture.runs.map(r=>r.state))].map(s=>[s,fixture.runs.filter(r=>r.state===s).length]))};
        if(u.pathname==='/runs') {let rows=fixture.runs.filter(r=>(!u.searchParams.get('project')||r.project===u.searchParams.get('project'))&&(!u.searchParams.get('state')||r.state===u.searchParams.get('state'))&&(!u.searchParams.get('q')||(r.title+' '+r.id).toLowerCase().includes(u.searchParams.get('q').toLowerCase()))&&(!u.searchParams.get('before')||r.cursor<Number(u.searchParams.get('before'))));return {rows:rows.slice(0,40),next:rows.length>40?rows[39].cursor:(width===930&&theme==='dark'&&!u.searchParams.get('q')&&!u.searchParams.get('state')&&!u.searchParams.get('before')?rows.at(-1)?.cursor:null)};}
        if(u.pathname==='/approvals')return {rows:u.searchParams.get('group')==='pending'?fixture.approvals:[],counts:width===1440&&theme==='dark'?{}:{pending:3,approved:0,other:0},can_decide:true,ticket:'synthetic'};
        if(u.pathname.startsWith('/jobs/')) {let job=fixture.runs.find(r=>r.id===decodeURIComponent(u.pathname.split('/').pop()))||fixture.runs[0];return {job,checks:[{name:'Unit tests',stage:'baseline',status:'passed',exit_code:0,required:true},{name:'Integration suite',stage:'candidate',status:'passed',exit_code:0,required:true}],attempts:[],usage:{requests:3,cost_usd:.12,input:1000,output:200,cache_read:300,cache_write:50},models:fixture.models.map(model=>({model,lane:'worker',requests:1,cost_usd:.03})),events:[],older_before:null};}
        if(u.pathname==='/floor')return {instance:width===390&&theme==='dark'?{...fixture.instance,key:'other-store'}:width===1440&&theme==='dark'?{...fixture.instance,status:'stored'}:fixture.instance,active:fixture.runs.filter(r=>active.includes(r.state)).slice(0,5),waiting:fixture.runs.filter(r=>r.state==='queued'),recent:fixture.runs.filter(r=>!active.includes(r.state)).slice(0,5),observed_at:1796700000};
        throw Error('Unexpected fixture endpoint '+p);
      });
      const colors=theme==='dark'?'--background:#191b1e;--foreground:#e2e2de;--ui-text-secondary:#b1b4b0;--ui-text-tertiary:#949891;--ui-accent:#d9af6e;--ui-stroke-secondary:#505351;--card:#25282b':'--background:#f4f2ed;--foreground:#252827;--ui-text-secondary:#555b56;--ui-text-tertiary:#666e67;--ui-accent:#956323;--ui-stroke-secondary:#c5c7c0;--card:#fff';
      await page.setContent(`<style>:root{${colors}}body{background:var(--background);color:var(--foreground);font:14px system-ui;margin:0}button{font:inherit;color:inherit;background:var(--card)}</style><main></main>`);
      await page.addScriptTag({content:built.outputFiles[0].text});
      await page.getByRole('heading',{name:'Proctor'}).waitFor();
      async function shot(name) {await page.waitForTimeout(100); const size=await page.evaluate(()=>({scroll:document.documentElement.scrollWidth,width:innerWidth}));assert.ok(size.scroll<=size.width,`${name} ${width} ${theme}: ${JSON.stringify(size)}`);assert.deepEqual(errors,[],`${name} ${width} ${theme}: page errors`);await page.screenshot({path:path.join(output,`${name}-${width}-${theme}.png`),animations:'disabled',fullPage:true});count++;}
      await page.locator('.pc-run').first().waitFor();
      const regression = id => !process.env.REGRESSION || process.env.REGRESSION === id;
      if(width===1440 && theme==='dark') {
        if(regression('D')) { await page.getByText('5 active in stored snapshot').waitFor({timeout:2000}); assert.equal(await page.getByText('Live activity',{exact:true}).count(),0); }
        await page.getByText('0 pending',{exact:true}).waitFor();
        assert.equal(await page.getByRole('tab',{name:'Approvals'}).locator('.pc-tab-count').textContent(),'0');
      }
      if(width===1440 && (regression('A') || regression('B'))) {
        await page.getByRole('button',{name:'New run',exact:true}).click();
        const dialog=page.getByRole('dialog',{name:'New development run'});
        if(regression('B')) assert.equal(await dialog.evaluate(el=>el.getBoundingClientRect().right),width,'drawer right edge');
        await dialog.getByLabel('Title',{exact:true}).fill('Synthetic title');
        await dialog.getByLabel('Goal',{exact:true}).fill('Synthetic fixture goal for review');
        await dialog.getByLabel('Acceptance criteria',{exact:true}).fill('Synthetic criteria satisfied');
        await dialog.getByRole('button',{name:'Review submission'}).click();
        if(regression('A')) {
          const ratios=await dialog.locator('h3,strong,p,li').evaluateAll(nodes=>{
            const lum=color=>{const c=document.createElement('canvas').getContext('2d');c.fillStyle=color;c.fillRect(0,0,1,1);return [...c.getImageData(0,0,1,1).data].slice(0,3).map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4).reduce((s,x,i)=>s+x*[.2126,.7152,.0722][i],0)};
            return nodes.map(el=>{let bg=el;while(bg && getComputedStyle(bg).backgroundColor==='rgba(0, 0, 0, 0)')bg=bg.parentElement; const a=lum(getComputedStyle(el).color),b=lum(getComputedStyle(bg).backgroundColor);return [el.textContent,(Math.max(a,b)+.05)/(Math.min(a,b)+.05)];});
          });
          assert.ok(ratios.length>=5 && ratios.every(([,n])=>n>=4.5),`${theme} confirmation contrast ${JSON.stringify(ratios)}`);
        }
        await dialog.getByRole('button',{name:'Close draft'}).click();
      }
      if(width===1440 && theme==='dark' && regression('E')) {
        await page.getByRole('tab',{name:'Projects',exact:true}).click();
        await page.getByRole('button',{name:/Ledger fixture/}).click();
        await page.getByText('Routing unavailable',{exact:true}).waitFor({timeout:2000});
        await page.getByRole('button',{name:'← Project directory'}).click();
        await page.getByRole('tab',{name:'Runs',exact:true}).click();
        await page.locator('.pc-run').first().waitFor();
      }
      if(width===390 && theme==='light') {await page.getByText('5 active in stored snapshot').waitFor(); assert.equal(await page.getByText('Live activity',{exact:true}).count(),0);}
      if(width===390 && theme==='dark') {await page.getByText(/Activity unavailable: snapshot does not match/).waitFor(); assert.equal(await page.getByText(/No active work in the live snapshot/).count(),0);}
      const contrasts=await page.locator('.pc-chip').evaluateAll(nodes=>{
        const canvas=document.createElement('canvas'); canvas.width=canvas.height=1; const c=canvas.getContext('2d');
        const rgba=color=>{c.clearRect(0,0,1,1);c.fillStyle=color;c.fillRect(0,0,1,1);return [...c.getImageData(0,0,1,1).data];};
        const lum=v=>v.slice(0,3).map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4).reduce((s,x,i)=>s+x*[.2126,.7152,.0722][i],0);
        return nodes.map(el=>{let bg=el;while(bg && rgba(getComputedStyle(bg).backgroundColor)[3]===0)bg=bg.parentElement;const a=lum(rgba(getComputedStyle(el).color)),b=lum(rgba(getComputedStyle(bg).backgroundColor));return [el.textContent,(Math.max(a,b)+.05)/(Math.min(a,b)+.05)];});
      });
      assert.ok(contrasts.length && contrasts.every(([,ratio])=>ratio>=4.5),`${theme} chip contrast ${JSON.stringify(contrasts)}`);
      if(width===930 && theme==='dark') { await page.getByText('Live activity',{exact:true}).waitFor(); await page.getByRole('button',{name:/^Filter in progress/}).click(); await page.waitForFunction(()=>document.querySelectorAll('.pc-run').length===15); assert.ok((await page.locator('.pc-run').first().innerText()).includes('j-rich-000')); await page.getByRole('button',{name:/^Filter failed/}).click(); await page.getByText('j-rich-008').waitFor(); assert.equal(await page.locator('.pc-run').count(),3); await page.getByRole('button',{name:/^Filter all runs/}).click(); await page.locator('.pc-run').first().waitFor(); }
      if(width===930 && theme==='dark') {
        assert.equal(await page.getByRole('button',{name:'Older runs'}).isEnabled(),true);
        await page.getByPlaceholder('Title or run ID').fill('j-rich-001');
        assert.equal(await page.getByRole('button',{name:'Older runs'}).isDisabled(),true,'pagination locked during debounce');
        await page.waitForFunction(()=>document.querySelectorAll('.pc-run').length===1);
        assert.ok((await page.locator('.pc-run').first().innerText()).includes('j-rich-001'));
        assert.equal(await page.getByText('Page 1',{exact:true}).count(),1);
        await page.getByPlaceholder('Title or run ID').fill('');
        await page.waitForFunction(()=>document.querySelectorAll('.pc-run').length===30);
      }
      if(width===1440 && theme==='light') {
        await page.addStyleTag({content:'main{margin-left:540px}'});
        const ledger=page.locator('.pc-ledger');
        assert.ok(await ledger.evaluate(el=>el.scrollWidth<=el.clientWidth+1),'narrow host pane clips ledger');
        assert.ok(await page.locator('.pc-runline').first().evaluate(el=>el.scrollWidth<=el.clientWidth+1),'narrow host pane clips columns');
        await shot('runs-narrow-pane');
        await page.addStyleTag({content:'main{margin-left:0}'});
      }
      await shot('runs');
      await page.locator('.pc-run').first().click();await page.getByRole('button',{name:'Checks & attempts'}).waitFor();await shot('dossier');
      for(const tab of ['Approvals','Projects','Usage','Signal House']) {await page.getByRole('tab',{name:tab,exact:true}).click(); if(tab==='Approvals')await page.getByText('Approve release candidate').waitFor();if(tab==='Projects')await page.getByRole('heading',{name:'Project directory'}).waitFor();if(tab==='Usage')await page.getByRole('heading',{name:'Gateway usage'}).waitFor();if(tab==='Signal House')await page.getByText('Engineering',{exact:true}).first().waitFor();await shot(tab.toLowerCase().replace(' ','-'));}
      await page.close();
    }
    console.log(`PASS ${count} synthetic screenshots; no horizontal overflow or page errors`);
  } finally {await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
