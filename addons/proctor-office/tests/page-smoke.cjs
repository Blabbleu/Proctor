// Browser contract smoke: real React + React Query, a thin SDK harness, fixture or captured API response.
// npm install in a scratch directory: esbuild react react-dom @tanstack/react-query playwright-core
// NODE_PATH=<scratch>/node_modules CHROME=<chromium executable> node tests/page-smoke.cjs [snapshot.json] [screenshot.png]
const assert = require("node:assert/strict"),
  fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os"),
  { execFileSync } = require("node:child_process");
const { chromium } = require("playwright-core");
const deps = (process.env.NODE_PATH || path.resolve(__dirname, '..', 'node_modules')).split(path.delimiter);
const entry = path.resolve(__dirname, "../desktop/plugin.js");
const fixtureJob = {
  id: "sample-1",
  project: "Sample project",
  title: "Inspect toolbar layout",
  role: "frontend",
  state: "implementing",
  department: "Engineering",
  model: "test-model",
  harness: "mock",
  step: "worker",
  round: 0,
  events: [{ ts: 1, kind: "launch" }],
};
async function main() {
  let missingFloor;
  assert.ok(fs.existsSync(entry), "pixel office desktop entry not implemented");
  const data = process.argv[2]
    ? JSON.parse(fs.readFileSync(process.argv[2]))
    : { active: [fixtureJob], recent: [], waiting: [], observed_at: 1 };
  const built = await require("esbuild").build({
    stdin: {
      contents: `import plugin from ${JSON.stringify(entry)}; import React from 'react'; import {createRoot} from 'react-dom/client'; import {QueryClientProvider,QueryClient} from '@tanstack/react-query'; const regs=[]; plugin.register({register:r=>regs.push(r),rest:(p,o)=>window.read(p,o),i18n:{register(){},t:k=>k}}); window.testRegistration={id:plugin.id,version:plugin.version,entries:regs.map(({id,area,data})=>({id,area,path:data.path}))};createRoot(document.querySelector('main')).render(React.createElement(QueryClientProvider,{client:new QueryClient()},regs.find(r=>r.area==='route').render()));`,
      resolveDir: __dirname,
    },
    nodePaths: deps,
    plugins: [
      {
        name: "sdk",
        setup(b) {
          b.onResolve({ filter: /^@hermes\/plugin-sdk$/ }, () => ({
            path: "sdk",
            namespace: "sdk",
          }));
          b.onLoad({ filter: /.*/, namespace: "sdk" }, () => ({
            resolveDir: __dirname,
            contents: `import React from 'react'; export {useQuery} from '@tanstack/react-query'; export const Button=(p)=>React.createElement('button',p); export const ROUTES_AREA='route',SIDEBAR_NAV_AREA='nav',PALETTE_AREA='palette',useValue=a=>React.useSyncExternalStore(cb=>{window.addEventListener('test-host-change',cb);return ()=>window.removeEventListener('test-host-change',cb)},a.get),host={state:{profile:{get:()=> window.testProfile === undefined ? 'default' : window.testProfile},connectionId:{get:()=> window.testConnection === undefined ? 'local' : window.testConnection}},navigate(){}};`,
          }));
        },
      },
    ],
    bundle: true,
    write: false,
    logLevel: "silent",
  });
  const browser = await chromium.launch({
    executablePath: process.env.CHROME,
    args: ["--no-sandbox"],
  });
  try {
    // Exercise the built entry with no gateway: these modes must never call REST.
    const local = await browser.newPage({viewport:{width:390,height:844}});
    const localRequests=[];
    local.on('request', request=>localRequests.push(request.url()));
    await local.route('**/*', route=>route.abort());
    let localReads=0;
    await local.exposeFunction('read',()=>{localReads++; throw Error('unexpected local-mode request')});
    await local.setContent('<main></main>');
    await local.evaluate(()=>{window.testConnection=null});
    await local.addScriptTag({content:built.outputFiles[0].text});
    await local.getByText('Connect to a gateway to view Proctor.').waitFor({timeout:3000});
    assert.deepEqual(await local.evaluate(()=>window.testRegistration),{id:'proctor-office',version:'1.5.1',entries:[{id:'page',area:'route',path:'/proctor-office'},{id:'nav',area:'nav',path:'/proctor-office'},{id:'open',area:'palette',path:undefined}]});
    await local.locator('summary').filter({hasText:'Explore locally'}).click({timeout:2000});
    await local.getByRole('button',{name:'Local demo',exact:true}).click();
    await local.getByText('Synthetic demo · not live').waitFor();
    assert.equal(await local.locator('main main').count(),0,'local demo must not nest main landmarks');
    assert.equal(await local.locator('.po-local .po').count(),0,'local demo must not nest workspace panes');
    const fallbackStyle=await local.locator('.po-local').evaluate(el=>({color:getComputedStyle(el).color,background:getComputedStyle(el).backgroundColor}));
    assert.deepEqual(fallbackStyle,{color:'rgb(232, 232, 228)',background:'rgb(25, 27, 30)'},'local theme fallbacks');
    assert.match(await local.locator('[data-local-snapshot]').innerText(),/active\s+5/i);
    assert.equal(await local.getByRole('tab').count(),0);
    await local.getByRole('button',{name:'Saved receipt',exact:true}).click();
    const input=local.getByLabel('Choose receipt JSON');
    const select=async value=>input.setInputFiles({name:'sensitive-path-secret.json',mimeType:'application/json',buffer:Buffer.from(value)});
    // Generate and import the actual first-run artifact, not a reconstructed fixture.
    const receiptDir=fs.mkdtempSync(path.join(os.tmpdir(),'office-first-run-'));
    try {
      const receiptPath=path.join(receiptDir,'receipt.json');
      const script=path.resolve(__dirname,'../../../examples/first_run.py');
      const output=execFileSync('/usr/bin/python3',['-B',script,'--receipt',receiptPath],{encoding:'utf8',timeout:120000});
      const generated=JSON.parse(fs.readFileSync(receiptPath,'utf8'));
      assert.deepEqual(JSON.parse(output),generated,'first-run stdout matches the saved artifact');
      assert.match(generated.job_id,/^sample-[0-9a-f]{32}$/);
      assert.match(generated.candidate_sha,/^[0-9a-f]{40}$/);
      assert.equal(generated.check,'sample');
      assert.equal(generated.passed,true);
      await input.setInputFiles(receiptPath);
      await local.getByText('Saved receipt · local snapshot').waitFor({timeout:3000});
      const fields=local.locator('[data-local-snapshot] dd');
      assert.deepEqual(await fields.allTextContents(),[generated.project,generated.job_id,generated.candidate_sha,generated.check,generated.passed ? 'Yes' : 'No']);
      assert.equal(localReads,0,'generated receipt must not call the gateway');
      assert.deepEqual(localRequests,[],'generated receipt must not make browser network requests');
      console.log('PASS genuine first-run receipt import, exact fields and no live calls:', generated.job_id, generated.candidate_sha, generated.check, generated.passed);
    } finally {
      fs.rmSync(receiptDir,{recursive:true,force:true});
    }
    const receipt={schema:1,project:'proctor-sample',job_id:'j0101-abcdef',candidate_sha:'a'.repeat(40),check:'sample',passed:true};
    await select(JSON.stringify(receipt));
    await local.getByText('Saved receipt · local snapshot').waitFor({timeout:3000});
    const snapshot=await local.locator('[data-local-snapshot]').innerText();
    assert.equal(await local.locator('main main, .po-local .po').count(),0,'receipt must not nest panes or landmarks');
    assert.deepEqual(await local.locator('[data-local-snapshot] dt').allTextContents(),['project','Job ID','Candidate SHA','check','passed']);
    for (const value of [receipt.project,receipt.job_id,receipt.candidate_sha,receipt.check]) assert.ok(snapshot.includes(value));
    assert.match(snapshot,/unverified/i);
    assert.ok(await local.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'receipt fits mobile');
    const duplicates=[
      JSON.stringify(receipt).replace('"passed":true','"passed":false,"passed":true'),
      JSON.stringify(receipt).replace('"passed":true','"passed":true,"p\\u0061ssed":false'),
      JSON.stringify(receipt).replace('"schema":1','"schema":1,"schema":1'),
      JSON.stringify(receipt).replace('"project":"proctor-sample"','"project":"proctor-sample","\\u0070roject":"proctor-sample"'),
    ];
    for (const [i,bad] of duplicates.entries()) {
      await select(JSON.stringify(receipt));
      await local.getByText('Saved receipt · local snapshot').waitFor();
      await select(bad);
      await local.getByRole('alert').filter({hasText:'Invalid receipt. Choose a valid receipt JSON.'}).waitFor({timeout:1500});
      assert.equal(await local.locator('[data-local-snapshot]').count(),0,'duplicate '+i+' clears prior snapshot');
      assert.equal(localReads,0,'duplicate receipt makes no REST calls');
      assert.deepEqual(localRequests,[],'duplicate receipt makes no network calls');
    }
    console.log('PASS conflicting and escaped duplicate receipt keys rejected without stale snapshot or calls');
    const escapedValid=JSON.stringify({...receipt,passed:false},null,2).replace('"schema"','"\\u0073chema"');
    await select(escapedValid);
    await local.getByText('Saved receipt · local snapshot').waitFor();
    assert.deepEqual(await local.locator('[data-local-snapshot] dd').allTextContents(),[receipt.project,receipt.job_id,receipt.candidate_sha,receipt.check,'No'],'unique escaped keys and false value remain valid');
    const sampleReceipt={...receipt,job_id:'sample-'+'b'.repeat(32)};
    await select(JSON.stringify(sampleReceipt));
    await local.getByText('Saved receipt · local snapshot').waitFor();
    assert.deepEqual(await local.locator('[data-local-snapshot] dd').allTextContents(),[sampleReceipt.project,sampleReceipt.job_id,sampleReceipt.candidate_sha,sampleReceipt.check,'Yes'],'sample first-run format remains valid');
    for (const bad of ['not JSON',JSON.stringify({...receipt,secret:'private-secret'}),JSON.stringify({...receipt,project:'../../private-secret'}),JSON.stringify({...receipt,job_id:'<img src=x onerror=alert(1)>'}),JSON.stringify({...receipt,job_id:'x'.repeat(97)}),JSON.stringify({...receipt,candidate_sha:'z'.repeat(40)}),JSON.stringify({...receipt,check:'private-secret\nline'}),JSON.stringify({...receipt,passed:'true'}),JSON.stringify({...receipt,schema:2}),JSON.stringify({schema:1}),JSON.stringify({version:1,counts:{active:1,waiting:0,recent:0}}), ' '.repeat(65537)]) {
      await select(bad);
      await local.getByRole('alert').filter({hasText:'Invalid receipt. Choose a valid receipt JSON.'}).waitFor();
      assert.equal(await local.locator('[data-local-snapshot]').count(),0);
      assert.ok(!(await local.locator('body').innerText()).includes('private-secret'));
      assert.ok(!(await local.locator('body').innerText()).includes('sensitive-path-secret'));
    }
    await select(JSON.stringify(receipt));
    await local.getByText('Saved receipt · local snapshot').waitFor();
    for (const [key,value] of [['testProfile','other'],['testConnection','other']]) {
      await local.evaluate(([key,value])=>{window[key]=value;window.dispatchEvent(new Event('test-host-change'))},[key,value]);
      // The host scope may reset the selected experience; in either case the receipt is gone.
      assert.equal(await local.locator('[data-local-snapshot]').count(),0, key+' change clears receipt');
      if (!(await local.getByLabel('Choose receipt JSON').count())) await local.getByRole('button',{name:'Saved receipt',exact:true}).click();
      await select(JSON.stringify(receipt));
      await local.getByText('Saved receipt · local snapshot').waitFor();
    }
    await local.getByRole('button',{name:'Local demo',exact:true}).click();
    await local.getByText('Synthetic demo · not live').waitFor();
    await local.getByRole('button',{name:'Saved receipt',exact:true}).click();
    assert.equal(await local.locator('[data-local-snapshot]').count(),0,'receipt is not persisted across mode changes');
    await local.evaluate(()=>{window.testConnection=null;window.dispatchEvent(new Event('test-host-change'))});
    await local.getByRole('button',{name:'Connected experience',exact:true}).click();
    await local.getByText('Connect to a gateway to view Proctor.').waitFor();
    assert.equal(localReads,0,'offline and local modes never query');
    assert.deepEqual(localRequests,[],'offline and local modes make no browser network requests');
    assert.ok(await local.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await local.close();
    console.log('PASS offline onboarding, receipt validation and registration');

    // Exercise both consumers against a synthetic, changing verified console pin.
    {
    const scoped = await browser.newPage();
    const floorRequests=[];
    // Exercise the actual FastAPI router in-process, without a listening service.
    missingFloor = JSON.parse(execFileSync(process.env.OFFICE_TEST_PYTHON || 'python3',['-c', `
import importlib.util, json, sys
from fastapi import FastAPI
from fastapi.testclient import TestClient
spec = importlib.util.spec_from_file_location('office_api', sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.discover = lambda: (None, {'key':'none','status':'not-detected','unit':None})
app = FastAPI(); app.include_router(m.router)
r = TestClient(app).get('/floor', params={'instance':'alpha'})
print(json.dumps({'status':r.status_code,'body':r.json()}))
`,path.resolve(__dirname,'../dashboard/plugin_api.py')],{encoding:'utf8'}));
    assert.equal(missingFloor.status,409);
    assert.equal(missingFloor.body.detail,'Instance changed; reopen the current floor.');
    let pin='alpha', floorMode='ok', floorGate=null, releaseFloor=null;
    const instance=key=>({key,unit:key+'.service',status:'running'});
    const occupant=key=>({...fixtureJob,id:key+'-job',title:key+' occupant'});
    await scoped.exposeFunction('read',async p=>{
      if(p==='/console') return {instance:pin==='none'?{key:'none',unit:null,status:'not-detected'}:instance(pin),controls:pin!=='none',projects:[]};
      if(p.startsWith('/floor')) {
        const selected=new URL(p,'https://fixture.invalid').searchParams.get('instance');
        floorRequests.push(selected);
        const mode=floorMode, gate=floorGate, requested=selected;
        if(gate) await gate;
        if(mode==='error') throw Error('synthetic floor error');
        if(requested!==pin) throw Object.assign(Error('HTTP '+missingFloor.status+' '+missingFloor.body.detail),{status:missingFloor.status});
        const key=mode==='wrong'?'wrong':requested || 'alpha';
        return {instance:instance(key),active:[occupant(key)],waiting:[],recent:[],observed_at:1};
      }
      if(p.startsWith('/runs?')) return {rows:[],next:null};
      if(p.startsWith('/approvals?')) return {counts:{pending:0},rows:[],can_decide:false};
      if(p.startsWith('/storage?')) return {instance:pin,observed_at:Date.now()/1000,status:'unknown',available_bytes:null,threshold_bytes:null,reserved_bytes:null,preview_eligible_bytes:null,last_recovered_bytes:null};
      throw Error('unexpected fixture request '+p);
    });
    await scoped.setContent('<main></main>');
    await scoped.addScriptTag({content:built.outputFiles[0].text});
    await scoped.locator('.pc-rail').getByText('alpha occupant').waitFor({state:'attached',timeout:3000});
    assert.ok(floorRequests.length && floorRequests.every(x=>x==='alpha'),'rail must query the verified instance');
    await scoped.getByRole('tab',{name:'Signal House'}).click();
    await scoped.getByRole('button',{name:/Inspect alpha-job/}).waitFor({timeout:3000});
    assert.ok(floorRequests.length>=2 && floorRequests.every(x=>x==='alpha'),'house must query the verified instance');
    floorMode='wrong';
    await scoped.getByRole('button',{name:'Refresh',exact:true}).click();
    await scoped.getByText('Office unavailable.',{exact:false}).waitFor({timeout:3000});
    assert.equal(await scoped.getByRole('button',{name:/Inspect (alpha|wrong)-job/}).count(),0,'wrong instance clears occupants');
    floorMode='ok';
    await scoped.getByRole('button',{name:'Refresh',exact:true}).click();
    await scoped.getByRole('button',{name:/Inspect alpha-job/}).waitFor({timeout:3000});
    pin='none';
    await scoped.getByRole('button',{name:'Refresh',exact:true}).click();
    await scoped.getByText('Office unavailable.',{exact:false}).waitFor({timeout:3000});
    assert.equal(await scoped.getByRole('button',{name:/Inspect alpha-job/}).count(),0,'409 clears house occupants');
    assert.equal(await scoped.getByText('Controls enabled',{exact:true}).count(),0,'409 locks console controls');
    await scoped.getByRole('button',{name:'Refresh console'}).click();
    await scoped.getByText('No local supervisor ledger found.',{exact:false}).waitFor({timeout:3000});
    pin='alpha';
    await scoped.getByRole('button',{name:'Refresh console'}).click();
    await scoped.getByText('alpha.service',{exact:false}).first().waitFor({timeout:3000});
    await scoped.getByRole('tab',{name:'Signal House'}).click();
    await scoped.getByRole('button',{name:/Inspect alpha-job/}).waitFor({timeout:3000});
    floorGate=new Promise(resolve=>{releaseFloor=resolve});
    const countBefore=floorRequests.length;
    await scoped.getByRole('button',{name:'Refresh',exact:true}).click();
    for(let i=0;i<100 && floorRequests.length===countBefore;i++) await scoped.waitForTimeout(20);
    assert.ok(floorRequests.length>countBefore,'old floor request started');
    pin='beta';
    await scoped.getByRole('button',{name:'Refresh console'}).click();
    await scoped.getByText('beta.service',{exact:false}).first().waitFor({timeout:3000});
    assert.equal(await scoped.getByRole('button',{name:/Inspect alpha-job/}).count(),0,'instance change clears old occupants');
    floorGate=null; releaseFloor();
    await scoped.waitForTimeout(200);
    assert.equal(await scoped.getByRole('button',{name:/Inspect alpha-job/}).count(),0,'late old response cannot restore occupants');
    await scoped.getByRole('tab',{name:'Signal House'}).click();
    await scoped.getByRole('button',{name:/Inspect beta-job/}).waitFor({timeout:3000});
    assert.ok(floorRequests.includes('beta'),'new selected instance is queried');
    floorMode='error';
    await scoped.getByRole('button',{name:'Refresh',exact:true}).click();
    await scoped.getByText('Office unavailable.',{exact:false}).waitFor({timeout:3000});
    assert.equal(await scoped.getByRole('button',{name:/Inspect beta-job/}).count(),0,'errors clear occupants');
    floorMode='wrong';
    await scoped.getByRole('tab',{name:'Runs'}).click();
    await scoped.locator('.pc-rail').getByText('Activity unavailable: snapshot does not match this instance.',{exact:true}).waitFor({state:'attached',timeout:3000});
    assert.equal(await scoped.locator('.pc-rail').getByText(/wrong occupant|beta occupant/).count(),0,'rail rejects mismatched instance');
    assert.equal(await scoped.getByText('Controls enabled',{exact:true}).count(),0,'rail mismatch locks console controls');
    pin='none'; floorMode='ok';
    await scoped.getByRole('button',{name:'Refresh console'}).click();
    await scoped.getByText('No local supervisor ledger found.',{exact:false}).waitFor({timeout:3000});
    const noPinCount=floorRequests.length;
    await scoped.getByRole('tab',{name:'Signal House'}).click();
    await scoped.waitForTimeout(250);
    assert.equal(floorRequests.length,noPinCount,'missing pin never queries floor');
    assert.ok(await scoped.getByRole('button',{name:'Refresh',exact:true}).isDisabled(),'missing pin cannot refresh floor');
    assert.equal(await scoped.locator('[data-sprite]').count(),0,'missing pin has no occupants');
    await scoped.close();
    console.log('PASS floor queries pin both views and reject stale, wrong-instance and error snapshots');
    }

    const page = await browser.newPage({
        viewport: { width: 930, height: 790 },
      }),
      errors = [];
    const pageRequests=[];
    page.on('request', request=>pageRequests.push(request.url()));
    page.on("pageerror", (e) => errors.push(e.message));
    data.instance ||= {
      key: "test-store",
      unit: "proctor-supervisor.service",
      status: "running",
    };
    let online = true;
    const preview=process.env.BRIEF_PREVIEW_JSON?JSON.parse(fs.readFileSync(process.env.BRIEF_PREVIEW_JSON,'utf8')):null;
    let submitted=0,cancelled=0,consoleDenied=false, decided=false, reads=0;
    let consoleGate=null, releaseConsole=null, consoleControls=true, requestPaths=[];
    let workflowMode='404', workflowPosts=[], workflowReads=0, storageMode='low', storageReads=0;
    let workflowGate=null, releaseWorkflow=null;
    const workflow = {project:'app',id:'release',title:'Release workflow',definition_sha256:'a'.repeat(64),nodes:[{id:'build',role:'frontend',depends_on:[],eligibility:'eligible',reason:'',job_id:null},{id:'ship',role:'reviewer',depends_on:['build'],eligibility:'blocked',reason:'Waiting for build',job_id:null}]};
    let identityFixture;
    await page.exposeFunction("read", async (p,o) => {
      reads++; requestPaths.push(p);
      if (online && p.startsWith('/storage?')) {
        storageReads++; assert.equal(new URL(p,'https://t.invalid').searchParams.get('instance'),'test-store');
        if (storageMode==='error') throw Error('private storage diagnostic');
        return {instance:storageMode==='wrong'?'wrong':'test-store',observed_at:Date.now()/1000+(storageMode==='stale'?-600:storageMode==='future'?600:0),status:storageMode==='unknown'?'unknown':storageMode==='ok'?'ok':'low',reason:'private server reason',available_bytes:storageMode==='unknown'?null:storageMode==='ok'?3221225472:1073741824,threshold_bytes:2147483648,reserved_bytes:null,preview_eligible_bytes:null,last_recovered_bytes:null};
      }
      if(p==="/console" && consoleGate) await consoleGate;
      if(consoleDenied && p==="/console") throw Error("HTTP 403 forbidden [private diagnostic detail]");
      if(online && p==="/console")return {instance:data.instance,ticket:consoleControls?"fixture-control":null,controls:consoleControls,states:{implementing:1},projects:[{id:"app",name:"Fixture project",roles:["frontend"],total:1,states:{implementing:1},registered:true,enabled:true,checks:["unit"],requests:1,cost_usd:0.125}]};
      if(online && p.startsWith('/approvals?')){const group=new URL(p,'https://t.invalid').searchParams.get('group');if(group==='other')return {counts:{other:1},rows:[{card_id:'unverified',project:'app',aid:'A8',digest:'b'.repeat(64),title:'Unverified fixture',body:'No receipt',state:'consumed',action:null,updated_at:1}],can_decide:false};return {counts:{pending:+!decided,approved:+decided},rows:(group===(decided?'approved':'pending'))?[{card_id:'c1',project:'app',aid:'A7',digest:'a'.repeat(64),title:'Owner fixture',body:'## A7 — Owner fixture\n- **What:** Accept **only this candidate** after `node --test`.\n- **Why:** The baseline failed; the candidate passed.\n- **Risk:** Keep the existing checks. Do not merge.\n- **Asked:** 2026-12-07T23:42:12Z',cands:JSON.stringify([['j1207-835cba','03d15e5b0a70ee24940a34c62e11192c9b9288ad']]),state:decided?'consumed':'open',action:decided?'approve':null,updated_at:1,...(preview||{})}]:[],can_decide:true,ticket:'owner-only'};}
      if(online && p.startsWith('/workflows?')) {
        workflowReads++; const instance=new URL(p,'https://t.invalid').searchParams.get('instance'); assert.equal(instance,data.instance.key);
        const gate=workflowGate, mode=workflowMode, fixture=identityFixture;
        if(gate) await gate;
        if(mode==='404') throw Error('HTTP 404 not found');
        if(mode==='unsupported') return {supported:false,reason:'Gateway too old',can_advance:false,workflows:[]};
        if(mode==='legacy-conflict') return {supported:true,mode:'plan-only',can_advance:false,workflows:[fixture]};
        if(mode==='enabled') return {supported:true,mode:'enabled',can_advance:true,workflows:[fixture || workflow]};
        if(mode==='identity' && instance==='test-store') return {supported:true,can_advance:false,workflows:[fixture]};
        return {supported:true,mode:'plan-only',reason:'Plan-only: legacy workflow admission is unsupported.',can_advance:false,workflows:mode==='empty'?[]:[{...workflow,nodes:workflow.nodes.map(n=>({...n,eligibility:'plan-only',reason:'Admission unsupported'}))}]};
      }
      if(online && p==='/workflows/advance') {workflowPosts.push(o.body); assert.equal(o.method,'POST'); if(workflowMode==='error') throw Error('HTTP 409 conflict'); return {ok:true};}
      if(online && p==='/approvals/decide'){assert.equal(o.method,'POST');assert.equal(o.body.ticket,'owner-only');assert.equal(o.body.card,'c1');assert.equal(o.body.decision,'approve');decided=true;return {recorded:true,card:'c1',decision:'approve'};}
      if(online && p.startsWith('/floor?')) {
        const requested=new URL(p,'https://t.invalid').searchParams.get('instance');
        if(data.instance.key==='none') throw Object.assign(Error('HTTP '+missingFloor.status+' '+missingFloor.body.detail),{status:missingFloor.status});
        assert.equal(requested,data.instance.key);
        return data;
      }
      if(online && p.startsWith("/runs?")) return {rows:[{...fixtureJob,project:"app"}],next:null};
      if(online && p==="/actions/submit") {assert.equal(o.method,"POST");assert.equal(o.body.project,"app");assert.equal(o.body.ticket,"fixture-control");submitted++;return {id:"j1207-123abc",state:"queued"};}
      if(online && p==="/actions/cancel"){assert.equal(o.body.job,"sample-1");assert.equal(o.body.project,"app");cancelled++;return {id:o.body.job,cancel_requested:1};}
      if (online && p.startsWith("/jobs/")) {
        const url = new URL(p, "https://test.invalid");
        assert.equal(url.searchParams.get("instance"), data.instance.key);
        const id = url.pathname.split("/").pop(),
          j = [...data.active, ...data.recent, ...data.waiting].find(
            (v) => v.id === id,
          );
        return {
          job: {...(j||fixtureJob),project:"app",acceptance:["Verify the toolbar"],cancel_requested:cancelled},checks:[{name:"layout check",stage:"candidate",status:"passed"}],attempts:[],
          usage: {
            cost_usd: 0.125,
            requests: 1,
            input: 100,
            output: 10,
            cache_read: 0,
            cache_write: 0,
          },
          models: [
            {
              model: "actual-test-model",
              lane: "worker",
              requests: 1,
              cost_usd: 0.125,
            },
          ],
          events: [
            {
              id: 1,
              ts: 2,
              kind: "launch",
              message: "Verified event for " + id,
            },
          ],
          older_before: null,
        };
      }
      if (!online) throw Error("offline");
      return data;
    });
    await page.setContent(
      "<style>:root{--background:#191b1e;--foreground:#e2e2de;--ui-text-secondary:#b1b4b0;--ui-text-tertiary:#949891;--ui-accent:#d9af6e;--ui-stroke-secondary:#505351;--card:#25282b}body{background:var(--background);color:var(--foreground);font:14px system-ui;margin:0}button{font:inherit;color:inherit;background:var(--card)}</style><main></main>",
    );
    await page.addScriptTag({ content: built.outputFiles[0].text });
    await page.evaluate(()=>{ const original=CanvasRenderingContext2D.prototype.fillRect; window.testCanvasPaints=0; CanvasRenderingContext2D.prototype.fillRect=function(...args){if(this.canvas.classList.contains('po-world')) window.testCanvasPaints++; return original.apply(this,args)}; });
    await page.getByRole("heading",{name:"Proctor"}).waitFor({timeout:2500});
    const storage=page.locator('[data-storage]');
    await storage.getByText('Storage: low',{exact:true}).waitFor({timeout:3000});
    // Switching away from an established connection detaches all live views.
    await page.locator('summary').filter({hasText:'Explore locally'}).click();
    await page.getByRole('button',{name:'Local demo',exact:true}).click();
    await page.getByText('Synthetic demo · not live').waitFor();
    const localStartReads=reads;
    await page.evaluate(()=>{window.dispatchEvent(new Event('focus'));document.dispatchEvent(new Event('visibilitychange'))});
    await page.waitForTimeout(500);
    assert.equal(reads,localStartReads,'demo must not query an existing connection');
    assert.equal(await page.getByRole('button',{name:'New run',exact:true}).count(),0);
    await page.getByRole('button',{name:'Saved receipt',exact:true}).click();
    await page.getByLabel('Choose receipt JSON').setInputFiles({name:'receipt.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(receipt))});
    await page.getByText('Saved receipt · local snapshot').waitFor();
    const localStartRequests=pageRequests.length;
    await page.getByLabel('Choose receipt JSON').setInputFiles({name:'receipt.json',mimeType:'application/json',buffer:Buffer.from(duplicates[1])});
    await page.getByRole('alert').filter({hasText:'Invalid receipt. Choose a valid receipt JSON.'}).waitFor();
    assert.equal(await page.locator('[data-local-snapshot]').count(),0,'invalid receipt clears the connected-to-local snapshot');
    assert.equal(reads,localStartReads,'receipt must not query an existing connection');
    assert.equal(pageRequests.length,localStartRequests,'receipt must not make network requests from an existing connection');
    consoleControls=false;
    consoleGate=new Promise(resolve=>{releaseConsole=resolve});
    const returnStart=requestPaths.length;
    await page.getByRole('button',{name:'Connected experience',exact:true}).click();
    for(let i=0;i<40 && !requestPaths.slice(returnStart).includes('/console');i++) await page.waitForTimeout(25);
    assert.ok(requestPaths.slice(returnStart).includes('/console'),'return must verify console');
    assert.ok(await page.getByRole('tab',{name:'Signal House'}).isDisabled(),'unverified tabs cannot start reads');
    await page.getByRole('tab',{name:'Signal House'}).evaluate(el=>el.click());
    await page.waitForTimeout(300);
    assert.deepEqual(requestPaths.slice(returnStart),['/console'],'no subordinate reads before fresh console');
    const pendingText=await page.locator('body').innerText();
    for(const stale of ['fixture-control','Controls enabled','Fixture project','proctor-supervisor.service','Inspect toolbar layout']) assert.ok(!pendingText.includes(stale),'no cached '+stale);
    assert.equal(await page.getByRole('button',{name:'New run',exact:true}).count(),0,'no cached controls');
    releaseConsole(); consoleGate=null;
    await page.getByText('Inspection mode',{exact:true}).waitFor({timeout:3000});
    await page.getByRole('button',{name:'New run',exact:true}).click();
    await page.getByText(/Inspection mode: you can draft here/).waitFor();
    await page.getByRole('button',{name:'Close draft',exact:true}).click();
    await page.getByRole('button',{name:'Local demo',exact:true}).click();
    await page.getByText('Synthetic demo · not live').waitFor();
    consoleControls=true; consoleDenied=true;
    const deniedStart=requestPaths.length;
    await page.getByRole('button',{name:'Connected experience',exact:true}).click();
    await page.getByRole('button',{name:'Retry console'}).waitFor({timeout:3000});
    assert.deepEqual(requestPaths.slice(deniedStart),['/console'],'failed verification must not start subordinate reads');
    assert.equal(await page.getByRole('button',{name:'New run',exact:true}).count(),0,'failed verification must not show cached controls');
    assert.ok(!(await page.locator('body').innerText()).includes('Fixture project'),'failed verification must not show cached data');
    consoleDenied=false;
    await page.getByRole('button',{name:'Retry console'}).click();
    await page.getByText('Controls enabled',{exact:true}).waitFor({timeout:3000});
    await page.locator('[data-storage]').getByText('Storage: low',{exact:true}).waitFor({timeout:3000});
    await page.locator('summary').filter({hasText:'Explore locally'}).click();
    console.log('PASS connected-to-local isolation and freshly verified return');

    assert.match(await storage.innerText(),/Available\s+1\.00 GiB/);
    assert.match(await storage.innerText(),/Minimum\s+2\.00 GiB/);
    for (const label of ['Reserved','Preview eligible','Last recovered']) assert.match(await storage.innerText(),new RegExp(label+'\\s+Unknown'));
    assert.ok(!(await storage.innerText()).includes('private server reason'));
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.locator('.pc-content').evaluate(el=>el.scrollWidth<=el.clientWidth+1),'storage fits mobile');
    await page.setViewportSize({width:930,height:790});
    for (const mode of ['wrong','stale','future','unknown','error']) {
      storageMode=mode; const before=storageReads;
      await page.getByRole('button',{name:'Refresh console'}).click();
      for(let i=0;i<30 && storageReads===before;i++) await page.waitForTimeout(50);
      assert.ok(storageReads>before,mode+' request made');
      await page.waitForTimeout(150);
      await page.locator('[data-storage][data-fetching="false"]').waitFor({timeout:3000});
      await storage.getByText('Storage: unknown',{exact:true}).waitFor({timeout:3000});
      assert.ok(!(await storage.innerText()).includes('1.00 GiB'),mode+' retains prior reading');
      assert.ok(!(await storage.innerText()).includes('private'));
      storageMode='low'; await page.getByRole('button',{name:'Refresh console'}).click();
      await storage.getByText('Storage: low',{exact:true}).waitFor({timeout:3000});
    }
    await page.evaluate(()=>{window.storageRealNow=Date.now;Date.now=()=>window.storageRealNow()+120000});
    await storage.getByText('Storage: unknown',{exact:true}).waitFor({timeout:4000});
    await page.evaluate(()=>{Date.now=window.storageRealNow});
    storageMode='ok'; await page.getByRole('button',{name:'Refresh console'}).click();
    await storage.getByText('Storage: ok',{exact:true}).waitFor({timeout:3000});
    assert.match(await storage.innerText(),/Available\s+3\.00 GiB/);
    data.instance={key:'archive',unit:'proctor-supervisor.service',status:'stored'};
    await page.getByRole('button',{name:'Refresh console'}).click();
    await storage.getByText('Storage: unknown',{exact:true}).waitFor({timeout:3000});
    await page.locator('.pc-instance').getByText(/stored/i).waitFor();
    await page.waitForTimeout(200); const stoppedReads=storageReads;
    await page.waitForTimeout(500); assert.equal(storageReads,stoppedReads,'stored instance must not be queried');
    assert.ok(!(await storage.innerText()).includes('3.00 GiB'),'switch clears previous reading');
    data.instance={key:'test-store',unit:'proctor-supervisor.service',status:'running'};
    storageMode='low'; await page.getByRole('button',{name:'Refresh console'}).click();
    await storage.getByText('Storage: low',{exact:true}).waitFor({timeout:3000});
    await page.getByRole('tab',{name:'Workflows',exact:true}).click({timeout:3000});
    await page.getByText(/backend upgrade/i).waitFor();
    assert.equal(workflowPosts.length,0);
    workflowMode='unsupported'; await page.getByRole('button',{name:'Refresh workflows'}).click(); await page.getByText(/Gateway too old/).waitFor();
    workflowMode='empty'; await page.getByRole('button',{name:'Refresh workflows'}).click();
    await page.getByText('Plan-only: legacy workflow admission is unsupported.').waitFor();
    await page.getByText('No workflows found.').waitFor();
    assert.equal(await page.getByRole('button',{name:/^Advance/}).count(),0);
    workflowMode='plan'; await page.getByRole('button',{name:'Refresh workflows'}).click();
    await page.getByText('Release workflow').waitFor();
    assert.ok((await page.locator('.pc-workflow').innerText()).includes('plan-only'));
    assert.ok(!(await page.locator('.pc-workflow').innerText()).includes('synthetic-job'),'legacy plan-only cannot claim a submitted job');
    assert.equal(await page.getByRole('button',{name:/advance/i}).count(),0);
    workflowMode='enabled'; await page.getByRole('button',{name:'Refresh workflows'}).click();
    await page.getByText('Mode: enabled').waitFor();
    await page.getByText('Release workflow').waitFor();
    assert.ok((await page.locator('main').innerText()).includes('frontend'));
    assert.ok((await page.locator('main').innerText()).includes('Mode: enabled'));
    assert.equal(await page.locator('.pc-workflow').getByText('Skill identity: unknown',{exact:true}).count(),1);
    assert.equal(await page.locator('.pc-workflow').getByText('Node pin metadata: match',{exact:true}).count(),0);
    assert.ok(!(await page.locator('.pc-workflow').innerText()).includes('synthetic-job'),'unsubmitted fixture has no job');
    assert.equal(await page.getByRole('button',{name:/^Advance/}).count(),0);
    assert.equal(workflowPosts.length,0);
    const card=page.locator('.pc-workflow');
    const waitCopy='Recorded disk capacity wait (advisory; not a current measurement).';
    identityFixture={...workflow,nodes:[{...workflow.nodes[0],capacity_wait:true},{...workflow.nodes[1],capacity_wait:false},{id:'legacy',role:'worker',depends_on:[],eligibility:'eligible'}]};
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    await card.getByText(waitCopy,{exact:true}).waitFor({timeout:3000});
    const nodes=card.locator('.pc-workflow-node');
    assert.equal(await nodes.nth(0).getByText(waitCopy,{exact:true}).count(),1);
    assert.equal(await nodes.nth(1).getByText(waitCopy,{exact:true}).count(),0);
    assert.equal(await nodes.nth(2).getByText(waitCopy,{exact:true}).count(),0);
    assert.match(await nodes.nth(0).innerText(),/eligible.*frontend/);
    assert.match(await nodes.nth(1).innerText(),/blocked.*reviewer/);
    assert.match(await nodes.nth(1).innerText(),/Waiting for build/);
    assert.equal(await page.getByRole('button',{name:/advance/i}).count(),0);
    for(const invalid of [null, 'true', 1, {}, []]) {
      identityFixture={...workflow,nodes:[{...workflow.nodes[0],capacity_wait:invalid}]};
      await page.getByRole('button',{name:'Refresh workflows'}).click();
      for(let i=0;i<120 && await page.getByRole('button',{name:'Refresh workflows'}).isDisabled();i++) await page.waitForTimeout(25);
      assert.equal(await page.getByRole('button',{name:'Refresh workflows'}).isDisabled(),false,'malformed wait refetch completed');
      await page.getByText('Workflow read failed. Refresh and check the gateway connection.').waitFor({timeout:3000});
      assert.equal(await card.count(),0,'malformed wait must hide old workflow');
    }
    identityFixture={...workflow,nodes:[{...workflow.nodes[0],eligibility:'submitted',job_id:'synthetic-job',capacity_wait:true}]};
    workflowMode='enabled'; await page.getByRole('button',{name:'Refresh workflows'}).click();
    await card.getByText(waitCopy,{exact:true}).waitFor({timeout:3000});
    assert.match(await card.innerText(),/submitted/);
    assert.match(await card.innerText(),/Job: synthetic-job/);
    workflowMode='404'; await page.getByRole('button',{name:'Refresh workflows'}).click();
    await page.getByText(/backend upgrade/i).waitFor({timeout:3000});
    assert.equal(await card.count(),0,'failed refetch hides the recorded wait');
    identityFixture={...workflow,nodes:[{...workflow.nodes[0],eligibility:'plan-only',capacity_wait:true}]};
    workflowMode='legacy-conflict';
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    await page.getByText('Workflow read failed. Refresh and check the gateway connection.').waitFor({timeout:3000});
    assert.equal(await card.count(),0,'plan-only wait is contradictory');
    identityFixture={...workflow,nodes:[{...workflow.nodes[0],eligibility:'plan-only',capacity_wait:false}]};
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    await card.getByText('Release workflow').waitFor({timeout:3000});
    assert.equal(await card.getByText(waitCopy,{exact:true}).count(),0,'false is not a wait, including plan-only');
    identityFixture={...workflow,nodes:[{...workflow.nodes[0],eligibility:'plan-only',capacity_wait:true}]};
    workflowMode='enabled'; await page.getByRole('button',{name:'Refresh workflows'}).click();
    await page.getByText('Workflow read failed. Refresh and check the gateway connection.').waitFor({timeout:3000});
    assert.equal(await card.count(),0,'plan-only node cannot claim a wait');
    console.log('PASS workflow capacity wait, validation, refetch and plan-only');
    identityFixture=undefined; workflowMode='enabled';
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    await card.getByText('Skill identity: unknown',{exact:true}).waitFor();
    assert.equal(await card.getByText('Node pin metadata: unknown',{exact:true}).count(),2);
    const pin='a'.repeat(64), other='b'.repeat(64), secret='SYNTHETIC_PRIVATE_CONTENT';
    const makeIdentity=(declared,checkout,comparison,metadata)=>({declared_sha256:declared,checkout,comparison,job_metadata:metadata,extra:secret});
    const setIdentity=async identity=>{
      identityFixture={...workflow,skill_identity:identity,nodes:[{...workflow.nodes[0],eligibility:'submitted',job_id:'synthetic-job'},{...workflow.nodes[1],eligibility:'blocked'}]};
      workflowMode='identity'; await page.getByRole('button',{name:'Refresh workflows'}).click();
    };
    await setIdentity(makeIdentity(pin,{version:'1.2.3',manifest_sha256:pin,extra:secret},'match',{build:'match',ship:'not_submitted'}));
    await card.getByText('Skill identity: match',{exact:true}).waitFor();
    assert.equal(await card.getByText('Node pin metadata: match',{exact:true}).count(),1);
    assert.equal(await card.getByText('Node pin metadata: not submitted',{exact:true}).count(),1);
    assert.ok((await card.innerText()).includes(pin));
    assert.ok((await card.innerText()).includes('1.2.3'));
    assert.ok(!(await card.innerText()).includes(secret));
    const submittedIdentityFixture=identityFixture;
    identityFixture={...identityFixture,nodes:[{...workflow.nodes[0],capacity_wait:true},workflow.nodes[1]],skill_identity:makeIdentity(pin,{version:'1.2.3',manifest_sha256:pin},'match',{build:'not_submitted',ship:'not_submitted'})};
    const eligibleIdentityFixture=identityFixture;
    workflowMode='enabled'; await page.getByRole('button',{name:'Refresh workflows'}).click();
    await page.getByText('Mode: enabled').waitFor();
    await card.getByText('Skill identity: match',{exact:true}).waitFor();
    assert.match(await card.innerText(),/eligible/,'adversarial enabled fixture has an eligible node');
    assert.equal(await card.getByText('Node pin metadata: not submitted',{exact:true}).count(),2);
    const assertNoAdvance=async phase=>{
      assert.equal(await page.getByRole('button',{name:/advance/i}).count(),0,phase+' has no advance buttons');
      assert.equal(workflowPosts.length,0,phase+' has no advance POSTs');
    };
    await assertNoAdvance('enabled compatible identity');
    await page.setViewportSize({width:390,height:844});
    for (const prefix of ['Declared SHA-256: ','Checkout version: ']) {
      await card.locator('p').filter({hasText:prefix}).scrollIntoViewIfNeeded();
      const pinLayout=await card.evaluate((el,{pin,prefix})=>{
        const p=[...el.querySelectorAll('p')].find(p=>p.textContent.startsWith(prefix));
        const node=[...p.childNodes].find(n=>n.nodeType===Node.TEXT_NODE && n.textContent.includes(pin));
        const range=document.createRange(), start=node.textContent.indexOf(pin); range.setStart(node,start); range.setEnd(node,start+pin.length);
        const rects=[...range.getClientRects()].map(r=>({left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width}));
        const clipped=[];
        for(let a=p;a;a=a.parentElement) {
          const s=getComputedStyle(a), b=a.getBoundingClientRect();
          if(s.visibility!=='visible' || s.display==='none' || Number(s.opacity)===0 || rects.some(r=>
            (/(hidden|clip|scroll|auto)/.test(s.overflowX) && (r.left<b.left-1 || r.right>b.right+1)) ||
            (/(hidden|clip|scroll|auto)/.test(s.overflowY) && (r.top<b.top-1 || r.bottom>b.bottom+1)))) clipped.push(a.className || a.tagName);
        }
        return {text:node.textContent.slice(start,start+pin.length),rects,clipped,documentWidth:document.documentElement.scrollWidth,viewport:innerWidth,height:innerHeight,cardWidth:el.scrollWidth,cardClient:el.clientWidth};
      },{pin,prefix});
      assert.equal(pinLayout.text,pin,'full '+prefix+'pin rendered');
      assert.ok(pinLayout.rects.length && pinLayout.rects.every(r=>r.width>0 && r.left>=0 && r.right<=pinLayout.viewport+1 && r.top>=0 && r.bottom<=pinLayout.height+1),'full pin visible at phone width: '+JSON.stringify(pinLayout));
      assert.deepEqual(pinLayout.clipped,[],'full pin not clipped or hidden by ancestors');
      assert.ok(pinLayout.documentWidth<=pinLayout.viewport && pinLayout.cardWidth<=pinLayout.cardClient+1,'skill pin does not overflow: '+JSON.stringify(pinLayout));
    }
    await page.setViewportSize({width:930,height:790});
    console.log('PASS enabled workflow compatible identity is read-only and full pin fits phone');
    identityFixture=submittedIdentityFixture;
    workflowMode='legacy-conflict';
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    await page.getByText('Workflow read failed. Refresh and check the gateway connection.').waitFor({timeout:3000});
    assert.equal(await card.count(),0,'contradictory plan-only response must not claim a submitted job');
    workflowMode='identity';
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    await card.getByText('Skill identity: match',{exact:true}).waitFor({timeout:3000});
    const assertNoWorkflow=async phase=>{
      const text=await page.locator('.pc-workflows').innerText();
      for(const stale of ['Release workflow',pin,'Skill identity: match','Node pin metadata: match',waitCopy]) assert.ok(!text.includes(stale),phase+' must hide '+stale);
    };
    // Start an old read, then lose console verification while the same console stays mounted.
    workflowGate=new Promise(resolve=>{releaseWorkflow=resolve});
    const releaseOld=releaseWorkflow, beforeOld=workflowReads;
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    for(let i=0;i<80 && workflowReads===beforeOld;i++) await page.waitForTimeout(25);
    assert.ok(workflowReads>beforeOld,'old workflow read started');
    consoleDenied=true;
    await page.getByRole('button',{name:'Refresh console'}).click();
    await page.getByText('Connect to a readable supervisor ledger to inspect workflows.').waitFor({timeout:3000});
    await assertNoWorkflow('denied console');
    const beforeRecovery=workflowReads;
    workflowGate=new Promise(resolve=>{releaseWorkflow=resolve});
    consoleDenied=false;
    await page.getByRole('button',{name:'Refresh console'}).click();
    for(let i=0;i<80 && workflowReads===beforeRecovery;i++) await page.waitForTimeout(25);
    assert.ok(workflowReads>beforeRecovery,'recovery must start a fresh workflow read');
    await assertNoWorkflow('recovery pending');
    releaseOld();
    await page.waitForTimeout(250);
    await assertNoWorkflow('late pre-denial response');
    releaseWorkflow(); workflowGate=null;
    await card.getByText('Skill identity: match',{exact:true}).waitFor({timeout:3000});

    // Also deliver an obsolete response after the new epoch has already succeeded.
    const freshIdentityFixture=identityFixture;
    identityFixture={...eligibleIdentityFixture,title:'OBSOLETE WORKFLOW',skill_identity:makeIdentity(other,{version:'2.0.0',manifest_sha256:other},'match',{build:'not_submitted',ship:'not_submitted'})};
    workflowMode='enabled';
    workflowGate=new Promise(resolve=>{releaseWorkflow=resolve});
    const releaseVeryLate=releaseWorkflow, beforeVeryLate=workflowReads;
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    for(let i=0;i<80 && workflowReads===beforeVeryLate;i++) await page.waitForTimeout(25);
    assert.ok(workflowReads>beforeVeryLate,'obsolete workflow read started');
    identityFixture=freshIdentityFixture; workflowMode='identity'; workflowGate=null; consoleDenied=true;
    await page.getByRole('button',{name:'Refresh console'}).click();
    await page.getByText('Connect to a readable supervisor ledger to inspect workflows.').waitFor({timeout:3000});
    consoleDenied=false;
    await page.getByRole('button',{name:'Refresh console'}).click();
    await card.getByText('Skill identity: match',{exact:true}).waitFor({timeout:3000});
    releaseVeryLate(); await page.waitForTimeout(250);
    const afterLate=await card.innerText();
    assert.ok(afterLate.includes(pin),'new epoch keeps its verified pin');
    assert.ok(!afterLate.includes(other) && !afterLate.includes('OBSOLETE WORKFLOW'),'late obsolete result cannot replace new epoch');
    await assertNoAdvance('late obsolete response');

    // A -> B -> A on the same mounted console: old A cannot authorize new A.
    identityFixture=eligibleIdentityFixture; workflowMode='enabled';
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    await card.getByText(waitCopy,{exact:true}).waitFor({timeout:3000});
    workflowGate=new Promise(resolve=>{releaseWorkflow=resolve});
    const releaseOldA=releaseWorkflow, beforeOldA=workflowReads;
    await page.getByRole('button',{name:'Refresh workflows'}).click();
    for(let i=0;i<80 && workflowReads===beforeOldA;i++) await page.waitForTimeout(25);
    assert.ok(workflowReads>beforeOldA,'old A workflow read started');
    workflowGate=null; workflowMode='identity'; identityFixture=submittedIdentityFixture;
    data.instance={key:'archive',unit:'proctor-supervisor.service',status:'stored'};
    await page.getByRole('button',{name:'Refresh console'}).click();
    await page.locator('.pc-instance').getByText(/stored/i).waitFor();
    await page.getByRole('tab',{name:'Workflows',exact:true}).click();
    await card.getByText('Skill identity: unknown',{exact:true}).waitFor();
    assert.equal(await card.getByText(waitCopy,{exact:true}).count(),0,'instance switch hides old capacity wait');
    workflowGate=new Promise(resolve=>{releaseWorkflow=resolve});
    const beforeNewA=workflowReads;
    data.instance={key:'test-store',unit:'proctor-supervisor.service',status:'running'};
    await page.getByRole('button',{name:'Refresh console'}).click();
    await page.locator('.pc-instance').getByText(/running/i).waitFor();
    await page.getByRole('tab',{name:'Workflows',exact:true}).click();
    for(let i=0;i<80 && workflowReads===beforeNewA;i++) await page.waitForTimeout(25);
    assert.ok(workflowReads>beforeNewA,'return to A must start a fresh workflow read');
    await assertNoWorkflow('return to A pending');
    releaseOldA();
    await page.waitForTimeout(250);
    await assertNoWorkflow('late previous A response');
    releaseWorkflow(); workflowGate=null;
    await card.getByText('Skill identity: match',{exact:true}).waitFor({timeout:3000});
    console.log('PASS workflow denial, recovery, A-B-A and late-response isolation');
    await assertNoAdvance('late A-B-A response');
    data.instance={key:'archive',unit:'proctor-supervisor.service',status:'stored'};
    await page.getByRole('button',{name:'Refresh console'}).click();
    await page.locator('.pc-instance').getByText(/stored/i).waitFor();
    await page.getByRole('tab',{name:'Workflows',exact:true}).click();
    await card.getByText('Skill identity: unknown',{exact:true}).waitFor();
    assert.ok(!(await card.innerText()).includes(pin),'instance switch must not reuse pin');
    data.instance={key:'test-store',unit:'proctor-supervisor.service',status:'running'};
    await page.getByRole('button',{name:'Refresh console'}).click();
    await page.locator('.pc-instance').getByText(/running/i).waitFor();
    await page.getByRole('tab',{name:'Workflows',exact:true}).click();
    await card.getByText('Skill identity: match',{exact:true}).waitFor();
    await page.locator('summary').filter({hasText:'Explore locally'}).click();
    await page.getByRole('button',{name:'Local demo',exact:true}).click();
    await page.getByText('Synthetic demo · not live').waitFor();
    const demoWorkflowReads=workflowReads;
    assert.ok(!(await page.locator('body').innerText()).includes(pin),'demo must not reveal connected pin');
    await page.waitForTimeout(250);
    assert.equal(workflowReads,demoWorkflowReads,'demo must not query workflows');
    workflowGate=new Promise(resolve=>{releaseWorkflow=resolve});
    consoleGate=new Promise(resolve=>{releaseConsole=resolve});
    await page.getByRole('button',{name:'Connected experience',exact:true}).click();
    assert.ok(!(await page.locator('body').innerText()).includes(pin),'unverified return must not reveal pin');
    releaseConsole(); consoleGate=null;
    await page.getByRole('tab',{name:'Workflows',exact:true}).click();
    for(let i=0;i<40 && workflowReads===demoWorkflowReads;i++) await page.waitForTimeout(25);
    assert.ok(workflowReads>demoWorkflowReads,'return must freshly query workflows');
    assert.ok(!(await page.locator('body').innerText()).includes(pin),'pending workflow read must not show previous pin');
    releaseWorkflow(); workflowGate=null;

    await card.getByText('Skill identity: match',{exact:true}).waitFor();
    await setIdentity(makeIdentity(pin,{version:'1.2.3',manifest_sha256:other},'drift',{build:'mismatch',ship:'not_submitted'}));
    await card.getByText('Skill identity: drift',{exact:true}).waitFor();
    await card.getByText('Node pin metadata: mismatch',{exact:true}).waitFor();
    await setIdentity(makeIdentity(pin,{version:'1.2.3',manifest_sha256:pin},'match',{build:'match',ship:'match'}));
    await card.getByText('Skill identity: unknown',{exact:true}).waitFor();
    assert.equal(await card.getByText('Node pin metadata: unknown',{exact:true}).count(),2);
    await setIdentity(makeIdentity(pin,null,'unverifiable',{build:'unverifiable',ship:'not_submitted'}));
    await card.getByText('Skill identity: unavailable',{exact:true}).waitFor();
    await card.getByText('Node pin metadata: unavailable',{exact:true}).waitFor();
    await setIdentity(makeIdentity(null,null,'unpinned',{build:'not_applicable',ship:'not_applicable'}));
    await card.getByText('Skill identity: unpinned',{exact:true}).waitFor();
    assert.equal(await card.getByText('Node pin metadata: not applicable',{exact:true}).count(),2);
    await setIdentity(makeIdentity(pin,{version:'1.2.3\n',manifest_sha256:pin},'match',{build:'match',ship:'not_submitted'}));
    await card.getByText('Skill identity: unknown',{exact:true}).waitFor();
    assert.equal(await card.getByText('Node pin metadata: unknown',{exact:true}).count(),2);
    await setIdentity(makeIdentity(pin,{version:'1.2.3',manifest_sha256:other},'match',{build:'match',ship:'not_submitted'}));
    await card.getByText('Skill identity: unknown',{exact:true}).waitFor();
    assert.equal(await card.getByText('Node pin metadata: unknown',{exact:true}).count(),2);
    await setIdentity(makeIdentity(pin,{version:secret,manifest_sha256:pin},'match',{build:secret,ship:'not_submitted'}));
    await card.getByText('Skill identity: unknown',{exact:true}).waitFor();
    assert.ok(!(await card.innerText()).includes(secret));
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.locator('.pc-content').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await page.setViewportSize({width:930,height:790});
    await page.getByRole('tab',{name:'Runs',exact:true}).focus();
    await page.keyboard.press('ArrowRight');
    assert.equal(await page.getByRole('tab',{name:'Approvals',exact:true}).getAttribute('aria-selected'), 'true');
    await page.getByRole('tab',{name:'Approvals',exact:true}).click({timeout:10000});
    if(preview){await page.getByRole('button').filter({hasText:preview.title}).click();const sheet=page.locator('article.pb-sheet');await page.setViewportSize({width:1040,height:1550});await sheet.scrollIntoViewIfNeeded();await sheet.screenshot({path:process.env.BRIEF_SHOT});await page.setViewportSize({width:390,height:844});assert.ok(await sheet.evaluate(el=>el.scrollWidth<=el.clientWidth+1));assert.equal(decided,false);console.log('PASS recorded card, desktop and mobile, no decision sent');return;}
    assert.equal(await page.getByRole('tab',{name:/^Needs approval/}).getAttribute('aria-selected'),'true');
    await page.getByRole('button',{name:/Owner fixture/}).click();const brief=page.locator('article').filter({has:page.getByRole('heading',{name:'Owner fixture',exact:true})});await brief.locator('strong').filter({hasText:'only this candidate'}).waitFor({timeout:2000});assert.equal(await brief.locator('code').filter({hasText:'node --test'}).count(),1);assert.ok(!(await brief.innerText()).includes('**What:**'));assert.equal(await brief.getByRole('heading',{name:'Risk',exact:true}).count(),1);assert.ok((await brief.innerText()).includes('03d15e5b0a70ee24940a34c62e11192c9b9288ad'));if(process.env.BRIEF_SHOT) await brief.screenshot({path:process.env.BRIEF_SHOT});await page.setViewportSize({width:390,height:844});assert.ok(await brief.evaluate(el=>el.scrollWidth<=el.clientWidth+1));await page.setViewportSize({width:930,height:790});await page.getByRole('button',{name:'Approve request',exact:true}).click();assert.equal(decided,false);await page.getByRole('button',{name:'Confirm approval',exact:true}).click();await page.getByText(/Recorded approval/).waitFor();await page.getByRole('tab',{name:/^Approved work/}).click();await page.getByRole('button',{name:/Owner fixture/}).waitFor();assert.equal(decided,true);
    await page.getByRole('tab',{name:/^Other history/}).click();
    await page.getByRole('button',{name:/Unverified fixture/}).click();
    assert.equal(await page.locator('.pb-status').textContent(),'Outcome unverified');
    await page.getByRole("tab",{name:"Projects",exact:true}).click();
    await page.getByRole("button",{name:/Fixture project/}).click();
    await page.getByRole('heading',{name:'Project configuration'}).waitFor();
    await page.locator('.pc-run').first().click();
    await page.getByRole('button',{name:'Checks & attempts'}).click();await page.getByText('layout check',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Logs & usage'}).click();await page.getByText('actual-test-model',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Cancel run',exact:true}).click();await page.getByRole('button',{name:'Keep running'}).click();assert.equal(cancelled,0);
    await page.getByRole('button',{name:'Cancel run',exact:true}).click();await page.getByRole('button',{name:'Confirm cancellation'}).click();await page.getByText(/Cancellation requested for sample-1/).waitFor();assert.equal(cancelled,1);
    await page.getByRole('button',{name:'← Run list'}).click();
    if(process.env.CONSOLE_SHOT) await page.screenshot({path:process.env.CONSOLE_SHOT});
    await page.getByRole("button",{name:"New run",exact:true}).click();
    assert.equal(await page.getByRole('dialog',{name:'New development run'}).count(),1);
    await page.getByLabel("Title",{exact:true}).fill("Fixture intake");
    await page.getByLabel("Goal",{exact:true}).fill("Create a small test fixture file");
    await page.getByLabel("Acceptance criteria",{exact:true}).fill("Fixture file is present");
    await page.getByRole("button",{name:"Review submission"}).click();
    assert.equal(submitted,0);
    await page.getByRole("button",{name:"Confirm submission"}).click();
    await page.getByText(/Submitted j1207-123abc/).waitFor();assert.equal(submitted,1);
    await page.getByRole("tab",{name:"Usage",exact:true}).click();
    await page.getByText("Gateway usage",{exact:true}).waitFor();
    await page.getByText('Runs by state',{exact:true}).waitFor();
    await page.getByText(/Model and token totals are unavailable/).waitFor();
    await page.getByRole('button',{name:'Show as table'}).click();
    assert.equal(await page.getByRole('table').first().getByText('$0.1250').count(),1);
    await page.getByRole('button',{name:'Show chart'}).click();
    await page.evaluate(()=>{window.__poNow = new Date(2026,0,1,12).getTime()});
    await page.getByRole("tab",{name:"Signal House",exact:true}).click();
    await page.locator('.po-light-day').waitFor();
    await page.getByRole('tab',{name:'Usage',exact:true}).click();
    await page.evaluate(()=>{window.__poNow = new Date(2026,0,1,23).getTime()});
    await page.getByRole('tab',{name:'Signal House',exact:true}).click();
    await page.locator('.po-light-night').waitFor();
    if (!process.env.REGRESSION || process.env.REGRESSION==='F') {
      await page.locator('canvas.po-world').scrollIntoViewIfNeeded();
      await page.waitForTimeout(300);
      const before=await page.evaluate(()=>window.testCanvasPaints);
      await page.waitForTimeout(250);
      assert.ok(await page.evaluate(n=>window.testCanvasPaints>n,before),'visible canvas paints');
      await page.locator('canvas.po-world').evaluate(el=>el.style.visibility='hidden');
      await page.waitForTimeout(650);
      const hidden=await page.evaluate(()=>window.testCanvasPaints);
      await page.waitForTimeout(700);
      assert.equal(await page.evaluate(()=>window.testCanvasPaints),hidden,'visibility:hidden stops canvas painting');
      await page.locator('canvas.po-world').evaluate(el=>el.style.visibility='visible');
      await page.waitForTimeout(700);
      assert.ok(await page.evaluate(n=>window.testCanvasPaints>n,hidden),'canvas repaints after visibility resumes');
    }
    await page.getByText("Engineering", { exact: true }).first().waitFor();
    // A wide, short host pane must show the bottom rooms without scrolling.
    await page.setViewportSize({width:1700,height:1030});
    const frameStyle = await page.addStyleTag({content:'main {height:780px;overflow:auto}'});
    await page.evaluate(()=>{scrollTo(0,0);document.querySelectorAll('main,.pc,.po').forEach(el=>el.scrollTop=0)});
    await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
    const bounds = await page.locator('.po-map-wrap').evaluate(el=>({bottom:el.getBoundingClientRect().bottom,limit:Math.min(innerHeight,document.querySelector('main').getBoundingClientRect().bottom)}));
    assert.ok(bounds.bottom<=bounds.limit+1,`floor bottom ${bounds.bottom} exceeds pane bottom ${bounds.limit}`);
    if (process.env.FIT_SHOT) await page.screenshot({path:process.env.FIT_SHOT,clip:{x:0,y:0,width:1700,height:780}});
    await frameStyle.evaluate(el=>el.remove());
    await page.setViewportSize({width:930,height:790});
    // The static map can render before the asynchronous live-floor query resolves.
    if (data.active.length) await page.getByRole('button', {name: new RegExp('Inspect ' + data.active[0].id)}).first().waitFor();
    await page.getByRole('button',{name:'Pause ambient'}).click();
    assert.equal(await page.locator('.po[data-ambient]').getAttribute('data-ambient'),'paused');
    await page.getByRole('button',{name:'Play ambient'}).click();
    assert.equal(await page.locator('.po[data-ambient]').getAttribute('data-ambient'),'playing');
    assert.equal(
      await page.locator("[data-sprite]").count(),
      data.active.length,
    );
    if (data.active.length) {
      await page
        .getByRole("button", {
          name: new RegExp("Inspect " + data.active[0].id),
        })
        .click();
      await page
        .getByText(data.active[0].title, { exact: true })
        .first()
        .waitFor();
    }
    if (data.active.length) {
      const dlg = page.getByRole("dialog");
      await page.getByRole('button',{name:'Open logs'}).click();
      await dlg
        .getByText("Verified event for " + data.active[0].id)
        .waitFor({ timeout: 1800 });
      await dlg.getByText("actual-test-model", { exact: true }).waitFor();
      await dlg.getByText("$0.1250", { exact: true }).first().waitFor();
      await page.keyboard.press("Escape");
      await page.keyboard.press("Escape");
    }
    assert.equal(
      await page.locator("svg[data-office-map]").count(),
      1,
      "one continuous office floor",
    );
    await page.getByRole("button", { name: "Demo shift", exact: true }).click();
    await page
      .getByText("Sample assignments · not live", { exact: true })
      .waitFor();
    assert.ok(await page.getByRole("button", {name:"Explore Review desk"}).count(), "review desk is independently represented");
    assert.equal(await page.locator("[data-sprite]").count(), 6);
    assert.ok((await page.locator('.po-bottom').innerText()).includes('5 occupied · 1 waiting'));
    assert.ok(await page.locator('.po-bubble').count());
    assert.ok(await page.locator('.po-bubble').first().evaluate(el=>el instanceof HTMLElement && parseFloat(getComputedStyle(el).fontSize)>=11),'bubble text remains readable in screen pixels');
    await page.getByRole('button',{name:'Explore Research',exact:true}).focus();
    await page.keyboard.press('Enter');
    assert.ok(await page.getByRole('button',{name:'Close inspector'}).evaluate(el=>document.activeElement===el));
    await page.keyboard.press('Escape');
    assert.ok(await page.getByRole('button',{name:'Explore Research',exact:true}).evaluate(el=>document.activeElement===el));
    await page
      .getByRole("button", { name: "Explore Research", exact: true })
      .click();
    await page.getByText("The reading room", { exact: true }).waitFor();
    await page.getByRole("button", { name: /Inspect demo-research/ }).click();
    await page
      .getByText("Compare indexing strategies", { exact: true })
      .first()
      .waitFor();
    await page.getByRole('button',{name:'Open logs'}).click();
    await page
      .getByRole("dialog")
      .getByText("Sample assignment entered the queue.")
      .waitFor();
    await page.getByRole("button", { name: "Close logs" }).click();
    await page.keyboard.press('Escape');
    assert.ok(await page.getByRole('button',{name:/Inspect demo-research/}).evaluate(el=>document.activeElement===el));
    await page.getByRole("button", { name: "Zoom in", exact: true }).click();
    await page.getByRole("button", { name: "Fit floor", exact: true }).click();
    if (process.env.HOUSE_SHOTS) {
      fs.mkdirSync(process.env.HOUSE_SHOTS,{recursive:true});
      for (const period of ['day','night']) {
        await page.getByRole('tab',{name:'Usage',exact:true}).click();
        await page.evaluate(hour=>{window.__poNow=new Date(2026,0,1,hour).getTime()},period==='day'?12:23);
        await page.getByRole('tab',{name:'Signal House',exact:true}).click();
        await page.getByRole('button',{name:'Demo shift',exact:true}).click();
        for (const theme of ['dark','light']) {
          await page.evaluate(theme=>{const s=document.documentElement.style; for(const [k,v] of Object.entries(theme==='dark'?{'--background':'#191b1e','--foreground':'#e2e2de','--card':'#25282b','--ui-text-secondary':'#b1b4b0','--ui-text-tertiary':'#949891','--ui-stroke-secondary':'#505351'}:{'--background':'#f4f1e9','--foreground':'#282828','--card':'#fffdf8','--ui-text-secondary':'#585b59','--ui-text-tertiary':'#6b706b','--ui-stroke-secondary':'#c7c5bd'}))s.setProperty(k,v)},theme);
          for (const [width,height] of [[390,844],[930,790],[1440,900],[1780,1000]]) {
            await page.setViewportSize({width,height});
            assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
            await page.screenshot({path:path.join(process.env.HOUSE_SHOTS,`${period}-${theme}-${width}.png`),animations:'disabled'});
            await page.getByRole('button',{name:/Inspect demo-build/}).click();
            await page.screenshot({path:path.join(process.env.HOUSE_SHOTS,`${period}-${theme}-${width}-inspector.png`),animations:'disabled'});
            await page.keyboard.press('Escape');
          }
        }
      }
      await page.setViewportSize({width:930,height:790});
    }
    if (process.argv[3]) await page.screenshot({ path: process.argv[3], animations: "disabled" });
    await page.getByRole('button',{name:'Pause ambient'}).click();
    await page.getByRole('button',{name:'Next handoff →'}).focus();
    await page.keyboard.press('Enter');
    await page.waitForTimeout(200);
    assert.equal(await page.locator('.po-walk').count(), 0, 'paused handoffs do not animate');
    await page.keyboard.press('Escape');
    if (!process.env.REGRESSION || process.env.REGRESSION==='C') assert.ok(await page.getByRole('button',{name:'Next handoff →'}).evaluate(el=>document.activeElement===el),'handoff opener regains focus');
    await page.getByRole('button',{name:'Play ambient'}).click();
    await page.getByRole('button',{name:'Live floor',exact:true}).click();
    await page.getByRole('button',{name:'Demo shift',exact:true}).click();
    await page.getByRole("button", { name: "Next handoff →" }).click();
    await page.locator('.po-walk [data-sprite="demo-build"]').waitFor();
    const beforeWalk=await page.locator('[data-sprite="demo-build"]').boundingBox();
    await page.waitForTimeout(350);
    const duringWalk=await page.locator('[data-sprite="demo-build"]').boundingBox();
    assert.ok(Math.hypot(beforeWalk.x-duringWalk.x,beforeWalk.y-duringWalk.y)>1,`handoff sprite moves on screen ${JSON.stringify({beforeWalk,duringWalk})}`);
    const frames=new Set(), directions=new Set();
    for(let n=0;n<8;n++){const walk=page.locator('.po-walk').filter({has:page.locator('[data-sprite="demo-build"]')});frames.add(await walk.getAttribute('data-walk-frame'));directions.add(await walk.getAttribute('data-facing'));await page.waitForTimeout(100)}
    assert.ok(frames.size>=3,'walk displays changing animation frames');
    assert.ok([...directions].every(d=>['left','right','up','down'].includes(d)),'walk faces along route');
    assert.equal(
      await page.locator(".po-detail dd").first().textContent(),
      "Verification",
    );
    await page.waitForTimeout(3100);
    await page.getByRole("button", { name: /Inspect demo-build/ }).focus();
    await page.keyboard.press("Enter");
    await page
      .locator(".po-detail h2")
      .getByText("Add keyboard navigation", { exact: true })
      .waitFor();
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Live floor", exact: true }).click();
    assert.equal(
      await page.locator("[data-sprite]").count(),
      data.active.length,
    );
    await page.setViewportSize({ width: 375, height: 720 });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.getByRole('button',{name:'Motion reduced'}).waitFor();
    assert.equal(await page.locator('.po[data-ambient]').getAttribute('data-ambient'),'paused');
    assert.ok(
      await page
        .locator("[data-sprite]")
        .evaluateAll((ns) =>
          ns.every((n) => getComputedStyle(n).animationName === "none"),
        ),
    );
    online = false;
    await page.getByRole("button", { name: "Refresh", exact:true }).click();
    await page.getByText(/Updates paused/).waitFor();
    assert.equal(await page.locator("[data-sprite].po-moving").count(), 0);
    // A worker beyond the room's desk capacity (9 in Engineering) remains reachable from the roster.
    const count = data.active.length;
    data.active = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"].map((id) => ({
      ...fixtureJob,
      id,
      title: "Desk " + id,
    }));
    online = true;
    await page.getByRole("button", { name: "Refresh", exact:true }).click();
    await page.getByText("Desk J", { exact: true }).click();
    await page.getByRole('button',{name:'Open logs'}).click();
    await page.getByRole("dialog").getByText("Verified event for J").waitFor();
    await page.getByRole("button", { name: "Close logs" }).click();
    await page.keyboard.press('Escape');
    await page.getByRole("button", { name: /Inspect J/ }).waitFor();
    assert.equal(await page.locator("[data-sprite]").count(), 1);
    await page.getByRole("button", { name: /Desk set 2\/2/ }).click();
    assert.equal(await page.locator("[data-sprite]").count(), 9);
    assert.ok(await page.locator('.po-bubble.crowded').count() >= 3, 'neighbouring desks collapse their bubbles');
    const dot=page.locator('.po-bubble.crowded').first();
    await dot.focus();
    assert.equal(await dot.locator('.po-bubble-text').isVisible(),true);
    assert.ok(await dot.getAttribute('title'));
    data.instance = { key: "none", status: "not-detected", unit: null };
    data.active = [];
    await page.getByRole("button", { name: "Refresh", exact:true }).click();
    await page.getByText('Office unavailable.',{exact:false}).waitFor();
    assert.equal(await page.getByRole('button',{name:/Inspect J/}).count(),0);
    await page.getByRole('button',{name:'Refresh console'}).click();
    await page.getByText('No local supervisor ledger found.',{exact:false}).waitFor();
    await page.getByRole('tab',{name:'Signal House',exact:true}).click();
    await page
      .getByText("Looking for a local supervisor…", { exact: true })
      .waitFor();
    await page.getByRole('button',{name:'Explore Research',exact:true}).click();
    await page.locator('.po-detail').getByText('Occupancy unavailable',{exact:true}).waitFor();
    await page.keyboard.press('Escape');
    data.instance = {
      key: "rediscovered",
      status: "running",
      unit: "swe-supervisor.service",
    };
    await page.getByText(/swe-supervisor\.service/).first().waitFor({timeout:11000});
    if (!await page.locator('.po-instance').count()) await page.getByRole('tab',{name:'Signal House',exact:true}).click();
    await page.locator('.po-instance').getByText('swe-supervisor.service',{exact:true}).waitFor();
    consoleDenied=true;
    await page.getByRole('tab',{name:'Runs',exact:true}).click();
    await page.getByRole('button',{name:'Refresh console'}).click();
    await page.getByText(/HTTP 403 · Plugin access denied/).waitFor({timeout:1800});
    await page.getByText('Stale data',{exact:true}).waitFor();
    assert.ok(await page.getByRole('button',{name:'Retry console'}).isVisible());
    assert.ok(!(await page.locator('body').innerText()).includes('[private diagnostic detail]'));
    assert.deepEqual(errors, []);
    console.log(
      "PASS live/demo isolation, handoff, overflow, mobile, offline; live fixture desks:",
      count,
    );
  } finally {
    await browser.close();
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
