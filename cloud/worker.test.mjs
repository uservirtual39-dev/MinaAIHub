import {test} from "node:test";
import assert from "node:assert/strict";
import {createHmac,webcrypto} from "node:crypto";
import worker,{parseCommand,allowedEvent,verifySlack} from "./worker.mjs";
if(!globalThis.crypto) globalThis.crypto=webcrypto;
const now=1777000000000, ts=String(now/1000), secret="synthetic-signing-secret";
const sign=(raw,t=ts)=>"v0="+createHmac("sha256",secret).update("v0:"+t+":"+raw).digest("hex");
const env={SLACK_CHANNEL_ID:"CEXAMPLE",SLACK_OWNER_ID:"UEXAMPLE"};
const event={type:"event_callback",event_id:"EvSynthetic",event:{type:"app_mention",channel:"CEXAMPLE",user:"UEXAMPLE",ts:"123.456",text:"<@UBOT> status"}};

test("parse only bounded commands",()=>{
  assert.deepEqual(parseCommand("<@UBOT> handoff gemini"),{op:"handoff",manager:"gemini"});
  assert.deepEqual(parseCommand("save t1 synthetic note"),{op:"save",id:"t1",text:"synthetic note"});
  assert.equal(parseCommand("execute arbitrary code").op,"help");
  assert.equal(parseCommand("handoff groq").op,"help");
  assert.equal(parseCommand("save t1 "+"x".repeat(1001)).op,"help");
});
test("only owner mention in allowed channel; never bot loops",()=>{
  assert.equal(allowedEvent(event,env),true);
  for (const patch of [{channel:"COTHER"},{user:"UOTHER"},{bot_id:"BOTHER"},{subtype:"bot_message"},{type:"message"}]) {
    assert.equal(allowedEvent({...event,event:{...event.event,...patch}},env),false);
  }
});
test("verify signatures and reject stale or altered payloads",async()=>{
  const payload=JSON.stringify(event);
  assert.equal(await verifySlack(payload,ts,sign(payload),secret,now),true);
  assert.equal(await verifySlack(payload+" ",ts,sign(payload),secret,now),false);
  assert.equal(await verifySlack(payload,ts,sign(payload),secret,now+301000),false);
  assert.equal(await verifySlack(payload,ts,"v0=bad",secret,now),false);
});
test("public route reveals no manager or private data",async()=>{
  const result=await worker.fetch(new Request("https://example.invalid/health"),{});
  const body=await result.json();
  assert.deepEqual(body,{service:"MinaAIHub",status:"ready",mode:"bounded-mvp"});
  assert.equal((await worker.fetch(new Request("https://example.invalid/tasks"),{})).status,404);
});
test("unsigned request rejected before storage or sends",async()=>{
  const request=new Request("https://example.invalid/slack/events",{method:"POST",body:JSON.stringify(event)});
  assert.equal((await worker.fetch(request,{SLACK_SIGNING_SECRET:secret},{})).status,401);
});
test("signed Slack challenge replies without touching database",async()=>{
  const t=String(Math.floor(Date.now()/1000)),raw=JSON.stringify({type:"url_verification",challenge:"synthetic"});
  const req=new Request("https://example.invalid/slack/events",{method:"POST",body:raw,headers:{"x-slack-signature":sign(raw,t),"x-slack-request-timestamp":t}});
  const result=await worker.fetch(req,{SLACK_SIGNING_SECRET:secret},{});
  assert.deepEqual(await result.json(),{challenge:"synthetic"});
});

import {chooseRoute,calculate,parseRouting,runRouting} from "./worker.mjs";
test("Arabic and English routing chooses one worker without external calls",()=>{
  assert.equal(chooseRoute("ترجم النص").worker,"cloudflare-ai");
  assert.equal(chooseRoute("research sources").worker,"tavily");
  assert.equal(chooseRoute("backtest 15m").worker,"kaggle");
  assert.equal(chooseRoute("build Python code").worker,"github-actions");
  assert.equal(chooseRoute("راجع النتائج").worker,"mistral");
  assert.equal(chooseRoute("research and translate","gemini").worker,"gemini");
  assert.equal(chooseRoute("فكر معايا","gemini").worker,"gemini");
  assert.equal(chooseRoute("research").externalCalls,0);
});
test("deterministic arithmetic is bounded and never evaluates text",()=>{
  assert.equal(calculate("mean","4,8,12"),8);
  assert.equal(calculate("multiply","19 23"),437);
  assert.equal(calculate("sum","-5 6"),1);
  assert.throws(()=>calculate("sum","1+2"));
  assert.throws(()=>calculate("mean","1000001"));
  assert.throws(()=>calculate("sum",Array(41).fill(1).join(" ")));
  assert.throws(()=>calculate("multiply","1 2 3"));
});
test("explicit public data gate and bounded input",()=>{
  assert.equal(parseRouting("work x summarize PRIVATE text"),null);
  assert.equal(parseRouting("work x summarize public "+"a".repeat(801)),null);
  assert.deepEqual(parseCommand("<@UBOT> calc x mean 1 2"),{op:"calc",id:"x",kind:"mean",input:"1 2"});
  assert.equal(parseCommand("route x بحث").op,"route");
  assert.equal(parseCommand("router-status").op,"router-status");
});
test("disabled AI never calls provider",async()=>{
  const db={prepare:()=>({run:async()=>({})})};
  let calls=0;
  const msg=await runRouting({op:"work",id:"x",input:"public test",kind:"summarize"},{DB:db,AI:{run:()=>{calls++}}},{manager:"chatgpt",epoch:1});
  assert.match(msg,/disabled/); assert.equal(calls,0);
});

import {DatabaseSync} from "node:sqlite";
function testDb(){
  const sql=new DatabaseSync(":memory:");
  sql.exec("CREATE TABLE hub_manager(singleton INTEGER PRIMARY KEY, epoch INTEGER); INSERT INTO hub_manager VALUES(1,1)");
  const DB={prepare(query){
    const s=sql.prepare(query);
    function wrap(args){return {bind(...a){return wrap(a)},async run(){return {meta:{changes:Number(s.run(...args).changes)}}},async first(){return s.get(...args)||null}}}
    return wrap([]);
  }};
  return {DB,sql};
}
test("real SQLite reservation, conflict, fingerprint cache and stale epoch",async()=>{
  const {DB,sql}=testDb(), state={manager:"chatgpt",epoch:1};
  try{
    const a={op:"calc",id:"a",kind:"multiply",input:"19 23"};
    assert.match(await runRouting(a,{DB},state),/437/);
    assert.match(await runRouting(a,{DB},state),/^CACHE HIT/);
    assert.match(await runRouting({...a,id:"b"},{DB},state),/^CACHE HIT/);
    assert.match(await runRouting({...a,input:"5 6"},{DB},state),/conflict/);
    sql.exec("UPDATE hub_manager SET epoch=2");
    assert.match(await runRouting({...a,id:"c",input:"5 6"},{DB},state),/manager changed/);
    assert.equal(sql.prepare("SELECT count(*) AS n FROM hub_dispatch").get().n,1);
  }finally{sql.close()}
});
test("AI single-call cap and failure never retry",async()=>{
  const {DB,sql}=testDb(),state={manager:"chatgpt",epoch:1};
  let calls=0,request;
  const env={DB,CF_AI_FREE_CONFIRMED:"yes",AI:{run:async(model,args)=>{
    calls++; request={model,args}; if(calls===2)throw new Error("synthetic failure");return {response:"synthetic answer"};
  }}};
  const cmd=i=>({op:"work",id:"a"+i,kind:"summarize",input:"public synthetic "+i});
  try{
    assert.match(await runRouting(cmd(1),env,state),/synthetic answer/);
    assert.equal(request.args.max_tokens,256);
    assert.match(await runRouting(cmd(1),env,state),/^CACHE HIT/);
    assert.match(await runRouting(cmd(2),env,state),/failed; stopped/);
    assert.match(await runRouting(cmd(2),env,state),/already failed/);
    assert.match(await runRouting(cmd(3),env,state),/synthetic answer/);
    assert.match(await runRouting(cmd(4),env,state),/daily cap/);
    assert.equal(calls,3);
  }finally{sql.close()}
});
