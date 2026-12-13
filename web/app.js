"use strict";
const $ = selector => document.querySelector(selector);
const main = $("#main");
const dialog = $("#dialog");
const escapeText = value => String(value ?? "").replace(/[&<>"']/g, c => "&#"+c.charCodeAt(0)+";");
const samples = {dallas:"Data Engineer, Dallas", bangalore:"Data Analyst, Bangalore"};
const stored = JSON.parse(localStorage.getItem("scout-runs") || "{}");
let id, brief, timer, requestNumber = 0;

function modal(title, content) {
  $("#dialog-title").textContent = title;
  $("#dialog-body").innerHTML = content;
  dialog.showModal();
}
$(".close").onclick = () => dialog.close();
$("#history").onclick = () => {
  const entries = [...Object.entries(stored).reverse(), ...Object.entries(samples)];
  modal("Saved runs", entries.map(([key, label]) =>
    '<button class="pick" data-id="'+escapeText(key)+'">'+escapeText(label)+
    '<small>'+(samples[key] ? "Sample brief" : "Local search")+'</small></button>').join(""));
  dialog.querySelectorAll(".pick").forEach(button => button.onclick = () => {
    dialog.close();
    navigate(button.dataset.id);
  });
};
$("#new").onclick = () => {
  modal("New search", '<form id="new-request"><label for="request">Who are you hiring and where?</label>'+
    '<textarea id="request" required maxlength="1000" placeholder="Senior data engineer in Dallas, Texas. Hybrid, salary in USD."></textarea>'+
    '<p class="muted">You can review the search terms before any listings are fetched.</p>'+
    '<div class="actions"><button class="primary">Create search plan</button></div></form>');
  $("#request").focus();
  $("#new-request").onsubmit = e => {
    e.preventDefault();
    const request = $("#request").value.trim();
    if (request) submit({request}, e.currentTarget);
  };
};
function navigate(key) {
  if (location.hash === "#"+key) load();
  else location.hash = key;
}
async function submit(payload, form) {
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const response = await fetch("/run", {method:"POST", headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const data = await response.json();
    if (!response.ok) throw new Error(data.message);
    if (payload.request) {
      stored[data.id] = payload.request.slice(0,90);
      localStorage.setItem("scout-runs",JSON.stringify(stored));
    }
    dialog.close();
    navigate(data.id);
  } catch (error) {
    button.disabled = false;
    form.querySelector(".error")?.remove();
    form.insertAdjacentHTML("beforeend",'<p class="error">'+escapeText(error.message)+'</p>');
  }
}

function progress(state) {
  const headings = {intake:"Understanding the request",search:"Searching job listings",
    extract:"Reading the postings",render:"Preparing the brief",clarify:"A little more detail",
    review:"Review search plan",error:"Search interrupted"};
  const interactive = ["review","clarify","error"].includes(state.stage);
  let body = "";
  if (state.stage === "clarify") {
    body = '<label for="answer">'+escapeText(state.question)+'</label><input id="answer" required maxlength="1000" autocomplete="off">'+
      '<div class="actions"><button class="primary">Continue</button></div>';
  } else if (state.stage === "review") {
    const plan = state.plan;
    body = '<p>'+escapeText(plan.place)+', '+escapeText(state.country.toUpperCase())+' &middot; Up to three searches within 5, 15 and 30 km.</p>'+
      '<label for="title0">Primary title and alternatives</label>'+
      [0,1,2].map(i => '<input id="title'+i+'" aria-label="Search title '+(i+1)+'" maxlength="90" '+(i===0?"required":"")+
        ' placeholder="Optional alternative" value="'+escapeText(plan.titles[i])+'">').join("")+
      '<div class="row"><label>Lookback (days)<input id="days" type="number" required min="1" max="90" value="'+plan.days+'"></label>'+
      '<label>Target matches<input id="target" type="number" required min="1" max="240" value="'+plan.target+'"></label></div>'+
      '<label for="memory">Search defaults for '+escapeText(state.country.toUpperCase())+'</label>'+
      '<select id="memory"><option value="once">Apply to this run only</option>'+
      '<option value="remember">Remember days and target across runs</option>'+
      (state.memory_used?'<option value="forget">Forget saved defaults after this run</option>':'')+'</select>'+
      (state.memory_used?'<p class="muted">Using saved days and target for this country. Edit them above to override.</p>':'')+
      '<p id="budget" class="muted"></p>'+
      '<p class="muted">Title edits change retrieval. The original role and preferences still determine relevance.</p>'+
      '<div class="actions"><button class="primary">Approve and search</button></div>';
  } else if (state.stage === "error") {
    body = '<p>'+escapeText(state.message)+'</p><div class="actions"><button class="primary">Retry saved step</button></div>';
  } else {
    body = (state.searches || []).map(s => '<p>'+escapeText(s.keywords || s.title)+' &middot; '+s.radius+' km &middot; '+s.rows+' returned</p>').join("");
    if (state.count) body += '<p class="muted">'+state.read+' of '+state.count+' distinct ads analyzed</p>';
  }
  main.innerHTML = '<section class="card focus"><p class="eyebrow">'+(interactive?"":'<span class="live"></span>')+
    'Market search</p><h1>'+headings[state.stage]+'</h1><p class="muted">'+escapeText(stored[id])+'</p><form>'+body+'</form></section>';
  if (state.stage === "review") {
    const showBudget = () => {
      const pages = Math.min(12, Math.max(1, Math.ceil(Number($("#target").value)/20)));
      $("#budget").textContent = "Up to "+pages+" page"+(pages===1?"":"s")+" per search. Larger targets use more API quota.";
    };
    $("#target").oninput = showBudget;
    showBudget();
  }
  if (interactive) {
    main.querySelector("form").onsubmit = e => {
      e.preventDefault();
      let answer = $("#answer")?.value.trim();
      if (state.stage === "review") {
        answer = {titles:[0,1,2].map(i=>$("#title"+i).value.trim()).filter(Boolean),
          days:Number($("#days").value),target:Number($("#target").value),memory:$("#memory").value};
      }
      submit({id,stage:state.stage,answer},e.currentTarget);
    };
  } else timer = setTimeout(load, 950);
}
async function load() {
  clearTimeout(timer);
  id = location.hash.slice(1) || "dallas";
  const number = ++requestNumber;
  try {
    const response = await fetch("/run/"+encodeURIComponent(id));
    const state = await response.json();
    if (number !== requestNumber) return;
    if (!response.ok) throw Error(state.message);
    if (state.stage === "complete") {
      brief = state.brief;
      report("overview");
    } else progress(state);
  } catch (e) {
    if (number === requestNumber) {
      main.innerHTML = '<div class="card focus"><h2>Unable to load this run</h2><p>'+escapeText(e.message)+
        '</p><button id="again" class="link">Try again</button></div>';
      $("#again").onclick = load;
    }
  }
}
function download() {
  const choices = ["json","md"];
  modal("Download brief",choices.map(ext => '<a class="pick" href="/run/'+encodeURIComponent(id)+
    '" download="'+escapeText(id)+'.'+ext+'">'+(ext==="md"?"Markdown (.md)":"Structured data (.json)")+'</a>').join(""));
  dialog.querySelectorAll("a").forEach((link,index)=>{
    link.onclick = async e=>{
      e.preventDefault();
      const res = await fetch("/download/"+encodeURIComponent(id)+"/"+choices[index]);
      if(!res.ok) {link.textContent = "File unavailable. Please reload.";return;}
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href=url; a.download=link.download; a.click();
      setTimeout(()=>URL.revokeObjectURL(url),5000);
      dialog.close();
    };
  });
}
function report(tab,skill) {
  const n = brief.evidence.length;
  const date = new Date(brief.plan.as_of+"T00:00Z").toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
  const tabs = {overview:"Overview",evidence:'Evidence <span>'+n+'</span>',log:"Search log"};
  main.innerHTML = '<div class="heading"><div><h1>'+escapeText(brief.recommended_title)+'</h1><div class="meta"><span>'+
    escapeText(brief.market)+'</span><span>'+date+'</span><span>'+brief.plan.days+' days</span>'+
    (samples[id]?'<span class="example">Sample brief</span>':'')+'</div></div>'+
    '<button class="download" id="download">&darr; &nbsp; Download brief</button></div>'+
    '<nav class="tabs">'+Object.entries(tabs).map(([key,label])=>'<button data-tab="'+key+'" class="'+
      (tab===key?"selected":"")+'">'+label+'</button>').join("")+'</nav><div id="view"></div>';
  $("#download").onclick = download;
  document.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>report(b.dataset.tab));
  if (tab==="overview") overview();
  if (tab==="evidence") evidence(skill);
  if (tab==="log") {
    $("#view").innerHTML = '<section class="card"><h2>Search log</h2><ul>'+
      brief.notes.map(n=>'<li>'+escapeText(n)+'</li>').join("")+'</ul></section>';
  }
}
function overview() {
  const pay = brief.compensation;
  const n = pay.total;
  const employers = Object.entries(brief.advertisers).sort((a,b)=>b[1]-a[1]);
  const stats = [[n,"Matching ads"],[employers.length,"Advertisers"],[brief.recent_count,"New in 7 days"]];
  const insights = brief.insights.map((s,i)=>'<button class="skill" data-skill="'+i+'"><span>'+escapeText(s.skill)+
    '</span><span class="track"><i style="width:'+100*s.evidence_count/n+'%"></i></span><strong>'+s.evidence_count+'/'+n+
    '</strong><span class="tag '+s.confidence+'">'+s.confidence+'</span></button>').join("");
  const exclusions = Object.entries(pay.exclusions).map(([note,count])=>'<li>'+count+' &middot; '+escapeText(note)+'</li>').join("");
  $("#view").innerHTML = '<div class="grid"><div class="stack"><section class="hero"><canvas aria-hidden="true"></canvas>'+
    '<div class="row"><span class="eyebrow">Hiring outlook</span><span class="tag">'+brief.outlook_confidence+' confidence</span></div>'+
    '<h2>'+escapeText(brief.outlook || "Insufficient data")+'</h2><p>'+escapeText(brief.reason)+'</p></section>'+
    '<section class="card"><h2>Most requested skills</h2><p class="muted">Select a skill to inspect its supporting ads.</p>'+
    (insights || '<p>No verified skills.</p>')+'</section>'+
    '<section class="card"><h2>Top advertisers</h2>'+ (employers.slice(0,5).map(([name,count])=>'<div class="company"><i>'+
      escapeText(name.charAt(0))+'</i><span>'+escapeText(name)+'</span><b>'+count+'</b></div>').join("")||"No named advertisers.")+
    '</section></div><div class="stack"><section class="card"><div class="row"><h2>Market snapshot</h2>'+
    '<button id="see" class="link">View evidence &rarr;</button></div><div class="metrics">'+
    stats.map(([v,k])=>'<div><strong>'+v+'</strong><small>'+k+'</small></div>').join("")+'</div><p class="muted">'+
    escapeText(brief.summary)+'</p></section><section class="card"><h2>Campaign recommendation</h2><p>'+
    escapeText(brief.recommendation)+'</p></section><section class="card"><h2>Compensation</h2>'+
    '<p>'+escapeText(brief.salary_band)+'</p><div class="metrics">'+(n?'<div><strong>'+Math.round(100*pay.disclosure_share)+
    '%</strong><small>Disclosed</small></div><div><strong>'+pay.comparable+'/'+n+'</strong><small>Comparable</small></div>'+
    '<div><strong>'+pay.currency+'</strong><small>Annual</small></div>':'')+'</div>'+
    (exclusions?'<details><summary>Why some ads were excluded</summary><ul>'+exclusions+'</ul></details>':'')+
    '</section></div></div>';
  $("#see").onclick=()=>report("evidence");
  document.querySelectorAll(".skill").forEach(b=>b.onclick=()=>report("evidence",brief.insights[b.dataset.skill].skill));
  draw();
}
function draw() {
  const c = $("canvas");
  if (!c) return;
  const w = c.clientWidth, h = c.clientHeight;
  c.width=w*2; c.height=h*2;
  const ctx=c.getContext("2d");
  ctx.scale(2,2);
  const gradient=ctx.createLinearGradient(0,0,w,0);
  gradient.addColorStop(0,"#70dcb800"); gradient.addColorStop(.55,"#70dcb84a");gradient.addColorStop(1,"#9affdccc");
  ctx.strokeStyle=gradient;
  for (let i=0;i<32;i++) {
    ctx.beginPath();ctx.moveTo(0,h*(.92+i*.02));
    ctx.bezierCurveTo(w*.75,h*(1.2-i*.023),w*.48,h*(.35+i*.04),w*1.05,h*(.06+i*.019));
    ctx.stroke();
  }
}
function evidence(skill="") {
  $("#view").innerHTML='<div class="row"><select id="filter" aria-label="Filter evidence by skill"><option value="">All skills</option>'+
    brief.insights.map(s=>'<option>'+escapeText(s.skill)+'</option>').join("")+'</select><span id="count" class="muted"></span></div><section id="sources"></section>';
  const filter=$("#filter");
  filter.value=skill;
  filter.onchange=()=>{
    const ads = brief.evidence.filter(j=>!filter.value || j.skills.includes(filter.value));
    $("#count").textContent=ads.length+" matching ads";
    $("#sources").innerHTML=ads.map(j=>{
      const url = new URL(j.link);
      return '<article class="card"><div class="row"><h3><a href="'+escapeText(url.href)+'" target="_blank" rel="noopener noreferrer">'+
        escapeText(j.title)+' &#8599;</a></h3><span class="muted">'+escapeText(j.created.slice(0,10))+'</span></div><small>'+
        escapeText(j.employer)+' &middot; ID '+escapeText(j.id)+'</small><p>'+escapeText(j.skills.join(" / ") || "No verified skills")+
        '</p><small>Pay: '+escapeText(j.pay.note)+'</small><a class="provider" href="'+escapeText(url.origin)+
        '" target="_blank" rel="noopener noreferrer">Adzuna</a></article>';
    }).join("") || '<p>No matching ads.</p>';
  };
  filter.onchange();
}
addEventListener("hashchange",load);
addEventListener("resize",draw);
load();
