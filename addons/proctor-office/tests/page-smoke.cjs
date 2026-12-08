// Browser contract smoke: real React + React Query, a thin SDK harness, fixture or captured API response.
// npm install in a scratch directory: esbuild react react-dom @tanstack/react-query playwright-core
// NODE_PATH=<scratch>/node_modules CHROME=<chromium executable> node tests/page-smoke.cjs [snapshot.json] [screenshot.png]
const assert = require("node:assert/strict"),
  fs = require("node:fs"),
  path = require("node:path");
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
  assert.ok(fs.existsSync(entry), "pixel office desktop entry not implemented");
  const data = process.argv[2]
    ? JSON.parse(fs.readFileSync(process.argv[2]))
    : { active: [fixtureJob], recent: [], waiting: [], observed_at: 1 };
  const built = await require("esbuild").build({
    stdin: {
      contents: `import plugin from ${JSON.stringify(entry)}; import React from 'react'; import {createRoot} from 'react-dom/client'; import {QueryClientProvider,QueryClient} from '@tanstack/react-query'; const regs=[]; plugin.register({register:r=>regs.push(r),rest:(p,o)=>window.read(p,o),i18n:{register(){},t:k=>k}}); if(!regs.some(r=>r.area==='nav'))throw Error('sidebar missing');createRoot(document.querySelector('main')).render(React.createElement(QueryClientProvider,{client:new QueryClient()},regs.find(r=>r.area==='route').render()));`,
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
            contents: `import React from 'react'; export {useQuery} from '@tanstack/react-query'; export const Button=(p)=>React.createElement('button',p); export const ROUTES_AREA='route',SIDEBAR_NAV_AREA='nav',PALETTE_AREA='palette',useValue=a=>a.get(),host={state:{profile:{get:()=> 'default'},connectionId:{get:()=> 'local'}},navigate(){}};`,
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
    const page = await browser.newPage({
        viewport: { width: 930, height: 790 },
      }),
      errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    data.instance ||= {
      key: "test-store",
      unit: "proctor-supervisor.service",
      status: "running",
    };
    let online = true;
    const preview=process.env.BRIEF_PREVIEW_JSON?JSON.parse(fs.readFileSync(process.env.BRIEF_PREVIEW_JSON,'utf8')):null;
    let submitted=0,cancelled=0,consoleDenied=false, decided=false;
    await page.exposeFunction("read", (p,o) => {
      if(consoleDenied && p==="/console") throw Error("HTTP 403 forbidden [private diagnostic detail]");
      if(online && p==="/console")return {instance:data.instance,ticket:"fixture-control",controls:true,states:{implementing:1},projects:[{id:"app",name:"Fixture project",roles:["frontend"],total:1,states:{implementing:1},registered:true,enabled:true,checks:["unit"],requests:1,cost_usd:0.125}]};
      if(online && p.startsWith('/approvals?')){const group=new URL(p,'https://t.invalid').searchParams.get('group');return {counts:{pending:+!decided,approved:+decided},rows:(group===(decided?'approved':'pending'))?[{card_id:'c1',project:'app',aid:'A7',digest:'a'.repeat(64),title:'Owner fixture',body:'## A7 — Owner fixture\n- **What:** Accept **only this candidate** after `node --test`.\n- **Why:** The baseline failed; the candidate passed.\n- **Risk:** Keep the existing checks. Do not merge.\n- **Asked:** 2026-12-07T23:42:12Z',cands:JSON.stringify([['j0101-abcdef','0123456789abcdef0123456789abcdef01234567']]),state:decided?'consumed':'open',action:decided?'approve':null,updated_at:1,...(preview||{})}]:[],can_decide:true,ticket:'owner-only'};}
      if(online && p==='/approvals/decide'){assert.equal(o.method,'POST');assert.equal(o.body.ticket,'owner-only');assert.equal(o.body.card,'c1');assert.equal(o.body.decision,'approve');decided=true;return {recorded:true,card:'c1',decision:'approve'};}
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
    await page.getByRole("heading",{name:"Proctor"}).waitFor({timeout:2500});
    await page.getByRole('button',{name:'Approvals',exact:true}).click({timeout:10000});
    if(preview){await page.getByRole('button').filter({hasText:preview.title}).click();const sheet=page.locator('article.pb-sheet');await page.setViewportSize({width:1040,height:1550});await sheet.scrollIntoViewIfNeeded();await sheet.screenshot({path:process.env.BRIEF_SHOT});await page.setViewportSize({width:390,height:844});assert.ok(await sheet.evaluate(el=>el.scrollWidth<=el.clientWidth+1));assert.equal(decided,false);console.log('PASS recorded card, desktop and mobile, no decision sent');return;}
    await page.getByRole('button',{name:/Owner fixture/}).click();const brief=page.locator('article').filter({has:page.getByRole('heading',{name:'Owner fixture',exact:true})});await brief.locator('strong').filter({hasText:'only this candidate'}).waitFor({timeout:2000});assert.equal(await brief.locator('code').filter({hasText:'node --test'}).count(),1);assert.ok(!(await brief.innerText()).includes('**What:**'));assert.equal(await brief.getByRole('heading',{name:'Risk',exact:true}).count(),1);assert.ok((await brief.innerText()).includes('0123456789abcdef0123456789abcdef01234567'));if(process.env.BRIEF_SHOT) await brief.screenshot({path:process.env.BRIEF_SHOT});await page.setViewportSize({width:390,height:844});assert.ok(await brief.evaluate(el=>el.scrollWidth<=el.clientWidth+1));await page.setViewportSize({width:930,height:790});await page.getByRole('button',{name:'Approve request',exact:true}).click();assert.equal(decided,false);await page.getByRole('button',{name:'Confirm approval',exact:true}).click();await page.getByText(/Recorded approval/).waitFor();await page.getByRole('button',{name:/^Approved work/}).click();await page.getByRole('button',{name:/Owner fixture/}).waitFor();assert.equal(decided,true);
    await page.getByRole("button",{name:"Projects",exact:true}).click();
    await page.getByRole("button",{name:/Fixture project/}).click();
    await page.locator('.pc-run').first().click();
    await page.getByRole('button',{name:'Checks & attempts'}).click();await page.getByText('layout check',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Logs & usage'}).click();await page.getByText('actual-test-model',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Cancel run',exact:true}).click();await page.getByRole('button',{name:'Keep running'}).click();assert.equal(cancelled,0);
    await page.getByRole('button',{name:'Cancel run',exact:true}).click();await page.getByRole('button',{name:'Confirm cancellation'}).click();await page.getByText(/Cancellation requested for sample-1/).waitFor();assert.equal(cancelled,1);
    await page.getByRole('button',{name:'← Run list'}).click();
    if(process.env.CONSOLE_SHOT) await page.screenshot({path:process.env.CONSOLE_SHOT});
    await page.getByRole("button",{name:"New run",exact:true}).click();
    await page.getByLabel("Title",{exact:true}).fill("Fixture intake");
    await page.getByLabel("Goal",{exact:true}).fill("Create a small test fixture file");
    await page.getByLabel("Acceptance criteria",{exact:true}).fill("Fixture file is present");
    await page.getByRole("button",{name:"Review submission"}).click();
    assert.equal(submitted,0);
    await page.getByRole("button",{name:"Confirm submission"}).click();
    await page.getByText(/Submitted j1207-123abc/).waitFor();assert.equal(submitted,1);
    await page.getByRole("button",{name:"Usage",exact:true}).click();
    await page.getByText("Gateway usage",{exact:true}).waitFor();
    await page.getByRole("button",{name:"Signal House",exact:true}).click();
    await page.getByText("Engineering", { exact: true }).first().waitFor();
    // The static map can render before the asynchronous live-floor query resolves.
    if (data.active.length) await page.getByRole('button', {name: new RegExp('Inspect ' + data.active[0].id)}).first().waitFor();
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
      await dlg
        .getByText("Verified event for " + data.active[0].id)
        .waitFor({ timeout: 1800 });
      await dlg.getByText("actual-test-model", { exact: true }).waitFor();
      await dlg.getByText("$0.1250", { exact: true }).first().waitFor();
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
    assert.equal(await page.locator("[data-sprite]").count(), 4);
    await page
      .getByRole("button", { name: "Explore Research", exact: true })
      .click();
    await page.getByText("The reading room", { exact: true }).waitFor();
    await page.getByRole("button", { name: /Inspect demo-research/ }).click();
    await page
      .getByText("Compare indexing strategies", { exact: true })
      .first()
      .waitFor();
    await page
      .getByRole("dialog")
      .getByText("Sample assignment entered the queue.")
      .waitFor();
    await page.getByRole("button", { name: "Close logs" }).click();
    await page.getByRole("button", { name: "Zoom in", exact: true }).click();
    await page.getByRole("button", { name: "Fit floor", exact: true }).click();
    if (process.argv[3]) await page.screenshot({ path: process.argv[3] });
    await page.getByRole("button", { name: "Next handoff →" }).click();
    await page.locator('.po-walk [data-sprite="demo-build"]').waitFor();
    assert.equal(
      await page.locator(".po-detail dd").first().textContent(),
      "Verification",
    );
    await page.waitForTimeout(2100);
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
    // A third worker in the same room remains reachable from the roster.
    const count = data.active.length;
    data.active = ["A", "B", "C"].map((id) => ({
      ...fixtureJob,
      id,
      title: "Desk " + id,
    }));
    online = true;
    await page.getByRole("button", { name: "Refresh", exact:true }).click();
    await page.getByText("Desk C", { exact: true }).click();
    await page.getByRole("dialog").getByText("Verified event for C").waitFor();
    await page.getByRole("button", { name: "Close logs" }).click();
    await page.getByRole("button", { name: /Inspect C/ }).waitFor();
    assert.equal(await page.locator("[data-sprite]").count(), 1);
    await page.getByRole("button", { name: /Desk set 2\/2/ }).click();
    assert.equal(await page.locator("[data-sprite]").count(), 2);
    data.instance = { key: "none", status: "not-detected", unit: null };
    data.active = [];
    await page.getByRole("button", { name: "Refresh", exact:true }).click();
    await page
      .getByText("Looking for a local supervisor…", { exact: true })
      .waitFor();
    data.instance = {
      key: "rediscovered",
      status: "running",
      unit: "swe-supervisor.service",
    };
    await page
      .getByText("swe-supervisor.service", { exact: true })
      .waitFor({ timeout: 11000 });
    consoleDenied=true;
    await page.getByRole('button',{name:'Runs',exact:true}).click();
    await page.getByRole('button',{name:'Refresh console'}).click();
    await page.getByText(/HTTP 403 · Plugin access denied/).waitFor({timeout:1800});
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
