// UI event-flow smoke test with mocked browser APIs; not a real browser test.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const html = fs.readFileSync(path.join(__dirname,"../extension/popup.html"),"utf8");
const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
const elements = new Map();
for (const id of ids) {
  elements.set(id,{value:"",textContent:"",hidden:html.includes(`id="${id}" hidden`),className:"",
    listeners:{},children:[],disabled:false,
    addEventListener(event,fn){this.listeners[event]=fn;},
    setAttribute(){},replaceChildren(){this.children=[];},append(child){this.children.push(child);},
    focus(){},select(){}});
}
let stored="", copied="", requestBody, fail=false;
const context = vm.createContext({
  document:{getElementById(id){assert.ok(elements.has(id),id);return elements.get(id);},createElement(){return {textContent:""};}},
  chrome:{storage:{local:{async get(){return {accessToken:stored}},async set(v){stored=v.accessToken;}}},
    tabs:{async query(){return [{id:1}]}},scripting:{async executeScript(){return [{result:"Selected text"}];}}},
  navigator:{clipboard:{async writeText(v){copied=v;}}},
  confirm:()=>true, AbortSignal,
  fetch:async (url, options)=>{
    assert.ok(url.startsWith("http://127.0.0.1:8765/"));
    assert.equal(options.headers.Authorization,"Bearer "+stored);
    if (fail) return {ok:false,status:502,json:async()=>({error:"Model unavailable"})};
    if (url.endsWith("/health")) return {ok:true,json:async()=>({status:"ok",model:"mock"})};
    requestBody=JSON.parse(options.body);
    return {ok:true,json:async()=>({optimized_prompt:"Better prompt",changes:["Clearer task"],questions:["What audience?"],model:"mock"})};
  }
});
vm.runInContext(fs.readFileSync(path.join(__dirname,"../extension/popup.js"),"utf8"),context);
const el=id=>elements.get(id);
const click=id=>el(id).listeners.click();
(async()=>{
  await new Promise(resolve => setImmediate(resolve));
  el("token").value="test-token-not-for-production-12345";
  await click("save");
  assert.equal(stored,el("token").value);
  await click("check");
  assert.match(el("status").textContent,/Local API connected/);
  await click("import");
  assert.equal(el("prompt").value,"Selected text");
  el("platform").value="universal";
  el("mode").value="balanced";
  el("context").value="For beginners";
  await click("optimize");
  assert.equal(requestBody.prompt,"Selected text");
  assert.equal(requestBody.context,"For beginners");
  assert.equal(el("result").hidden,false);
  assert.equal(el("output").value,"Better prompt");
  assert.equal(el("changes").children[0].textContent,"Clearer task");
  assert.equal(el("questions").children[0].textContent,"What audience?");
  el("output").value="Edited result";
  await click("copy");
  assert.equal(copied,"Edited result");
  fail=true;
  await click("optimize");
  assert.equal(el("status").textContent,"Model unavailable");
  assert.equal(el("optimize").disabled,false);
  assert.equal(el("result").hidden,true);
  console.log("Popup event-flow smoke test passed (mock browser and model APIs).");
})().catch(e=>{console.error(e);process.exitCode=1;});
