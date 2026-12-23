// MinaAIHub cloud control plane MVP. No arbitrary tool execution.
const encoder = new TextEncoder();
const MANAGERS = ["chatgpt", "gemini"];
const MAX_TESTS = 3;
const MODEL = "gemini-3.1-flash-lite";
const ident = /^[A-Za-z0-9_-]{1,80}$/;

export function parseCommand(text) {
  const cmd = String(text || "").replace(/^<@[A-Z0-9]+>\s*/, "").trim();
  if (["status", "test-gemini", "test-instinct"].includes(cmd)) return { op: cmd };
  const handoff = /^handoff (chatgpt|gemini)$/.exec(cmd);
  if (handoff) return {op: "handoff", manager: handoff[1]};
  const save = /^save ([A-Za-z0-9_-]{1,40}) ([\s\S]{1,1000})$/.exec(cmd);
  if (save) return {op: "save", id:save[1], text:save[2]};
  const show = /^show ([A-Za-z0-9_-]{1,40})$/.exec(cmd);
  if (show) return {op: "show", id:show[1]};
  return {op: "help"};
}

export function allowedEvent(payload, env) {
  const e = payload.event;
  return payload.type === "event_callback" && typeof payload.event_id === "string" &&
    ident.test(payload.event_id) && e?.type === "app_mention" &&
    e.channel === env.SLACK_CHANNEL_ID && e.user === env.SLACK_OWNER_ID &&
    !e.bot_id && !e.subtype && typeof e.ts === "string" && /^[0-9]+\.[0-9]+$/.test(e.ts);
}

export async function verifySlack(raw, timestamp, signature, secret, now=Date.now()) {
  if (!secret || !/^\d{10}$/.test(timestamp || "") || !/^v0=[a-f0-9]{64}$/.test(signature || ""))
    return false;
  if (Math.abs(now / 1000 - Number(timestamp)) > 300) return false;
  const key = await crypto.subtle.importKey("raw", encoder.encode(secret), {name:"HMAC", hash:"SHA-256"}, false, ["verify"]);
  const bytes = Uint8Array.from(signature.slice(3).match(/../g), n => parseInt(n,16));
  return crypto.subtle.verify("HMAC", key, bytes, encoder.encode("v0:" + timestamp + ":" + raw));
}

async function manager(db) {
  const row = await db.prepare("SELECT manager, epoch FROM hub_manager WHERE singleton=1").first();
  if (!row || !MANAGERS.includes(row.manager)) throw new Error("state unavailable");
  return row;
}

async function postSlack(env, channel, text, thread=null) {
  const data = {channel, text, mrkdwn:false, parse:"none", link_names:false, unfurl_links:false, unfurl_media:false};
  if (thread) data.thread_ts = thread;
  const result = await fetch("https://slack.com/api/chat.postMessage", {
    method:"POST", redirect:"error", headers:{"Authorization":"Bearer "+env.SLACK_BOT_TOKEN,"Content-Type":"application/json"},
    body:JSON.stringify(data), signal:AbortSignal.timeout(10000)});
  if (!result.ok || !(await result.json()).ok) throw new Error("slack failed");
}

async function reserve(db, provider, epoch=null) {
  const day = new Date().toISOString().slice(0,10);
  await db.prepare("INSERT OR IGNORE INTO hub_quota(day,provider,used) VALUES(?,?,0)").bind(day,provider).run();
  const r = await db.prepare("UPDATE hub_quota SET used=used+1 WHERE day=? AND provider=? AND used<? AND (? IS NULL OR EXISTS (SELECT 1 FROM hub_manager WHERE singleton=1 AND manager='gemini' AND epoch=?))")
    .bind(day,provider,MAX_TESTS,epoch,epoch).run();
  return r.meta.changes === 1;
}

async function geminiTest(env, epoch) {
  if (env.GEMINI_FREE_CONFIRMED !== "yes" || !env.GEMINI_API_KEY) return "Gemini disabled: free-tier attestation/key required.";
  if (!(await reserve(env.DB,"gemini",epoch))) return "MinaAIHub daily test cap reached or manager changed.";
  const r = await fetch("https://generativelanguage.googleapis.com/v1beta/models/"+MODEL+":generateContent",{
    method:"POST",redirect:"error",headers:{"x-goog-api-key":env.GEMINI_API_KEY,"Content-Type":"application/json"},
    body:JSON.stringify({contents:[{parts:[{text:"Synthetic public arithmetic test. What is 19 times 23? Reply only 437."}]}],
      generationConfig:{maxOutputTokens:128,temperature:0}}),signal:AbortSignal.timeout(20000)});
  if (!r.ok) return "Gemini HTTP "+r.status+"; stopped, no retry or fallback.";
  const body = await r.json();
  const result = body.candidates?.[0]?.content?.parts?.filter(p=>!p.thought).map(p=>p.text||"").join("").trim();
  return result === "437" ? "Gemini synthetic inference: PASS (437)." : "Gemini response received; exact test not confirmed.";
}

async function processEvent(payload, env) {
  const e = payload.event;
  const dedup = await env.DB.prepare("INSERT OR IGNORE INTO hub_events(id,created) VALUES(?,?)")
    .bind(payload.event_id, Math.floor(Date.now()/1000)).run();
  if (dedup.meta.changes !== 1) return;
  // Only keep recent event IDs; signed requests older than five minutes are rejected.
  await env.DB.prepare("DELETE FROM hub_events WHERE created<?").bind(Math.floor(Date.now()/1000)-86400*2).run();
  const cmd = parseCommand(e.text);
  const state = await manager(env.DB);
  let reply;
  if(cmd.op === "status") {
    const row = await env.DB.prepare("SELECT count(*) AS n FROM hub_tasks").first();
    reply = "MinaAIHub: manager="+state.manager+"; epoch="+state.epoch+"; saved checkpoints="+row.n+
      "; Gemini smoke="+(env.GEMINI_FREE_CONFIRMED==="yes"?"enabled":"disabled")+".";
  } else if(cmd.op === "handoff") {
    if(cmd.manager===state.manager) reply="Already active: "+state.manager;
    else {
      // No overlapping manager writes: compare-and-swap the observed epoch.
      const result=await env.DB.prepare("UPDATE hub_manager SET manager=?,epoch=epoch+1 WHERE singleton=1 AND epoch=?")
        .bind(cmd.manager,state.epoch).run();
      reply=result.meta.changes===1 ? "Active manager is now "+cmd.manager+"; previous epoch fenced." : "Handoff conflict; no change.";
    }
  } else if(cmd.op === "save") {
    const row=await env.DB.prepare("SELECT count(*) AS n FROM hub_tasks").first();
    if(row.n>=20) reply="Checkpoint cap reached; no new data stored.";
    else {
      // Owner saves private notes explicitly; no transmission to model APIs.
      const result=await env.DB.prepare("INSERT OR IGNORE INTO hub_tasks(id,note,epoch) SELECT ?,?,epoch FROM hub_manager WHERE singleton=1 AND epoch=? AND (SELECT count(*) FROM hub_tasks)<20")
        .bind(cmd.id,cmd.text,state.epoch).run();
      reply=result.meta.changes===1 ? "Checkpoint saved: "+cmd.id : "Checkpoint not saved (duplicate, cap or manager changed).";
    }
  } else if(cmd.op === "show") {
    const row=await env.DB.prepare("SELECT note FROM hub_tasks WHERE id=?").bind(cmd.id).first();
    // Slack channel visibility is unchanged; user explicitly requested this display.
    reply=row ? "Checkpoint "+cmd.id+": "+row.note.replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c])) : "Checkpoint not found.";
  } else if(cmd.op === "test-instinct") {
    if(!env.INSTINCT_USER_ID || !/^U[A-Z0-9]+$/.test(env.INSTINCT_USER_ID)) reply="Instinct ID not configured.";
    else if(!(await reserve(env.DB,"instinct"))) reply="MinaAIHub daily test cap reached.";
    else {
      // Explicit single test; no model output is interpreted as a command.
      // Slack mentions require Slack formatting, so use a fixed controlled body.
      const response=await fetch("https://slack.com/api/chat.postMessage",{
        method:"POST",redirect:"error",headers:{"Authorization":"Bearer "+env.SLACK_BOT_TOKEN,"Content-Type":"application/json"},
        body:JSON.stringify({channel:e.channel,text:"<@"+env.INSTINCT_USER_ID+"> TEST-HUB-"+payload.event_id+" | Reply once with 437 for 19 x 23. No other action.",unfurl_links:false,unfurl_media:false}),
        signal:AbortSignal.timeout(10000)});
      if(!response.ok || !(await response.json()).ok) reply="Instinct test send not confirmed.";
      else reply="Instinct synthetic request sent once; inspect its actual reply separately.";
    }
  } else if(cmd.op === "test-gemini") {
    if(state.manager!=="gemini") reply="Gemini is standby. Owner must explicitly handoff first.";
    else reply=await geminiTest(env,state.epoch);
  } else reply="Commands: status | handoff gemini | handoff chatgpt | save ID NOTE | show ID | test-gemini | test-instinct.";
  // No model output/actions beyond the fixed test. Replies only in the authorized channel.
  await postSlack(env,e.channel,reply,e.thread_ts||e.ts);
}

export default {
  async fetch(request,env,ctx) {
    const path=new URL(request.url).pathname;
    if(path==="/health" && request.method==="GET") return Response.json({service:"MinaAIHub",status:"ready",mode:"bounded-mvp"});
    if(path!=="/slack/events" || request.method!=="POST") return new Response("not found",{status:404});
    try {
      if(Number(request.headers.get("content-length")||0)>32768) return new Response("too large",{status:413});
      const raw=await request.text();
      if(raw.length>32768) return new Response("too large",{status:413});
      if(!await verifySlack(raw,request.headers.get("x-slack-request-timestamp"),request.headers.get("x-slack-signature"),env.SLACK_SIGNING_SECRET))
        return new Response("unauthorized",{status:401});
      const payload=JSON.parse(raw);
      if(payload.type==="url_verification" && typeof payload.challenge==="string") return Response.json({challenge:payload.challenge});
      if(!allowedEvent(payload,env)) return new Response("ignored");
      ctx.waitUntil(processEvent(payload,env).catch(()=>{}));
      return new Response("accepted");
    } catch { return new Response("invalid request",{status:400}); }
  }
};
