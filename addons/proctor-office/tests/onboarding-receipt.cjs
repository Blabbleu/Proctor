// Test the receipt parser as shipped in the generated desktop bundle.
const {readFileSync}=require('node:fs');
const {runInNewContext}=require('node:vm');
const assert=require('node:assert/strict');
const path=require('node:path');
const source=readFileSync(path.join(__dirname,'../desktop/plugin.js'),'utf8');
const start=source.indexOf('function receiptSnapshot(');
assert.ok(start>=0,'receiptSnapshot parser must be present');
const end=source.indexOf('\nfunction LocalSnapshot(',start);
assert.ok(end>start);
const parse=runInNewContext(source.slice(start,end)+'\nreceiptSnapshot');
const good={schema:1,project:'proctor-sample',job_id:'j0101-abcdef',candidate_sha:'a'.repeat(40),check:'sample',passed:true};
assert.equal(JSON.stringify(parse(good)),JSON.stringify(good));
const sample={...good,job_id:'sample-'+'b'.repeat(32)};
assert.equal(JSON.stringify(parse(sample)),JSON.stringify(sample));
for(const bad of [null,[],{}, {...good,extra:'secret'}, {...good,project:'../secret'}, {...good,job_id:'x'.repeat(97)}, {...good,job_id:'<svg>'}, {...good,job_id:'sample-'+'A'.repeat(32)}, {...good,job_id:'j0101-ABCDEF'}, {...good,job_id:good.job_id+'\n'}, {...good,candidate_sha:'z'.repeat(40)}, {...good,candidate_sha:good.candidate_sha+'\n'}, {...good,check:'sample\nsecret'}, {...good,check:'sample\n'}, {...good,passed:1}, {...good,schema:2}, {version:1,counts:{active:1,waiting:0,recent:0}}]) assert.throws(()=>parse(bad));
console.log('PASS built receipt parser: hosted and sample formats and malicious rejects');
