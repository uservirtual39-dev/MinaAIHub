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
