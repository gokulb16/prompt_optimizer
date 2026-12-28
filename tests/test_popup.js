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
let stored="", copied="", requestBody, fail=false, ready=true, sidebarOpened=false;
const context = vm.createContext({
  document:{getElementById(id){assert.ok(elements.has(id),id);return elements.get(id);},createElement(){return {textContent:""};}},
  location:{pathname:"/popup.html"},
  chrome:{windows:{async getCurrent(){return {id:7}}},sidePanel:{open:async options=>{assert.equal(options.windowId,7);sidebarOpened=true;}},storage:{local:{async get(){return {accessToken:stored}},async set(v){stored=v.accessToken;}}},
    tabs:{async query(){return [{id:1}]}},scripting:{async executeScript(){return [{result:"Selected text"}];}}},
  navigator:{clipboard:{async writeText(v){copied=v;}}},
  confirm:()=>true, AbortSignal, setInterval, clearInterval,
  fetch:async (url, options)=>{
    assert.ok(url.startsWith("http://127.0.0.1:8765/"));
    assert.equal(options.headers.Authorization,"Bearer "+stored);
    if (fail) return {ok:false,status:502,json:async()=>({error:"Model unavailable"})};
    if (url.endsWith("/health")) return {ok:true,json:async()=>({status:"ok",model:"qwen3.5:9b",model_ready:ready,note:ready?"Installed":"Model is missing"})};
    requestBody=JSON.parse(options.body);
    return {ok:true,json:async()=>({optimized_prompt:"Better prompt",changes:["Clearer task"],questions:["What audience?"],warnings:["Possible numeric omission"],elapsed_ms:1234,metrics:{load_ms:200,output_tokens:25,tokens_per_second:5},model:"qwen3.5:9b"})};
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
  assert.match(el("status").textContent,/Installed/);
  ready=false;
  await click("check");
  assert.equal(el("status").className,"error");
  assert.match(el("status").textContent,/Model is missing/);
  await click("sidebar");
  assert.equal(sidebarOpened,true);
  await click("import");
  assert.equal(el("prompt").value,"Selected text");
  el("platform").value="universal";
  assert.match(html, /<option value="fast" selected>/);
  el("mode").value="fast";
  el("context").value="For beginners";
  await click("optimize");
  assert.equal(requestBody.prompt,"Selected text");
  assert.equal(requestBody.context,"For beginners");
  assert.equal(requestBody.mode,"fast");
  assert.equal(el("waiting").hidden,true);
  assert.match(el("metrics").textContent,/Load 0.2 s · 25 generated tokens · 5.0 tokens\/s/);
  assert.equal(el("result").hidden,false);
  assert.equal(el("output").value,"Better prompt");
  assert.equal(el("changes").children[0].textContent,"Clearer task");
  assert.equal(el("questions").children[0].textContent,"What audience?");
  assert.equal(el("warnings").children[0].textContent,"Possible numeric omission");
  assert.match(el("model").textContent,/qwen3.5:9b · 1.2 s/);
  el("output").value="Edited result";
  await click("copy");
  assert.equal(copied,"Edited result");
  fail=true;
  await click("optimize");
  assert.equal(el("status").textContent,"Model unavailable");
  assert.equal(el("optimize").disabled,false);
  assert.equal(el("result").hidden,true);
  assert.equal(el("waiting").hidden,true);
  await click("clear");
  assert.equal(el("prompt").value,"");
  assert.equal(el("context").value,"");
  assert.equal(el("output").value,"");
  assert.equal(el("warnings").children.length,0);
  console.log("Popup and sidebar event-flow smoke test passed (mock browser and model APIs).");
})().catch(e=>{console.error(e);process.exitCode=1;});
