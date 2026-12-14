"use strict";
const $ = selector => document.querySelector(selector);
const main = $("#main");
const dialog = $("#dialog");
const escapeText = value => String(value ?? "").replace(/[&<>"']/g, c => "&#"+c.charCodeAt(0)+";");
const samples = {dallas:"Data Engineer, Dallas", bangalore:"Data Analyst, Bangalore"};
const hosted = window.scoutHosted;
const historyStore = hosted ? sessionStorage : localStorage;
const stored = JSON.parse(historyStore.getItem("scout-runs") || "{}");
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
$("#about").onclick = () => {
  modal("About Scout",
    '<div class="intro"><p class="eyebrow">Talent market scout</p><h3>Plan your next hiring campaign</h3>'+
    '<p>See which skills local employers ask for and what pay they disclose.</p></div>'+
    '<ol class="how"><li><strong>Describe the hire.</strong> Give Scout a role and city.</li>'+
    '<li><strong>Review the plan.</strong> Edit titles and dates before searching Adzuna.</li>'+
    '<li><strong>Check the evidence.</strong> Select a skill to see the ads behind it.</li></ol>'+
    '<section class="author" aria-labelledby="about-me"><h3 id="about-me">About me</h3>'+
    '<p>Hi, I&rsquo;m Manipal. I built Scout so you can trace a hiring recommendation back to the job ads and see where the evidence runs out.</p></section>'+
    '<div class="actions"><button id="try-search" class="primary">Try a search <span aria-hidden="true">&rarr;</span></button>'+
    '<a class="secondary" id="github-profile" href="https://github.com/Manipal03" target="_blank" rel="noopener noreferrer">My GitHub <span aria-hidden="true">&#8599;</span></a></div>'+
    '<p class="credit">Built for the <strong>Joveo</strong> AI Enablement Engineer Fellowship.</p>');
  $("#try-search").onclick = () => {
    dialog.close();
    $("#new").click();
  };
};
$("#new").onclick = () => {
  modal("New search", '<form id="new-request"><label for="request">Who are you hiring and where?</label>'+
    '<textarea id="request" required maxlength="1000" placeholder="Senior data engineer in Dallas, Texas. Hybrid, salary in USD."></textarea>'+
    '<div class="examples"><span>Try an example</span><button type="button">Data Analyst, Bangalore</button>'+
    '<button type="button">Engineer, Texas</button></div>'+
    '<p class="muted">Add seniority, work mode or currency if they matter. You can edit the plan before Scout searches.</p>'+
    '<div class="actions"><button class="primary">Create search plan</button></div></form>');
  if (hosted) hosted.promptCode($("#new-request"));
  $("#request").focus();
  dialog.querySelectorAll(".examples button").forEach(button => button.onclick = () => {
    $("#request").value = button.textContent;
    $("#request").focus();
  });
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
  const button = form.querySelector("button.primary");
  button.disabled = true;
  const label = button.textContent;
  button.textContent = payload.request ? "Understanding request..." : "Continuing...";
  try {
    let data;
    if (hosted) {
      data = await hosted.send(payload,form);
    } else {
      const response = await fetch("/run", {method:"POST", headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
      data = await response.json();
      if (!response.ok) throw new Error(data.message);
    }
    if (payload.request) {
      stored[data.id] = payload.request.slice(0,90);
      historyStore.setItem("scout-runs",JSON.stringify(stored));
    }
    dialog.close();
    window.scrollTo(0,0);
    navigate(data.id);
  } catch (error) {
    button.disabled = false;
    button.textContent = label;
    form.querySelector(".error")?.remove();
    form.insertAdjacentHTML("beforeend",'<p class="error">'+escapeText(error.message)+'</p>');
  }
}

// Searching and analyzing can repeat together when there are too few matches.
function steps(stage) {
  const current = {intake:0, clarify:0, review:1, search:2, extract:2, render:3, complete:4}[stage];
  if (current == null) return "";
  return '<ol class="steps" aria-label="Search progress">'+
    ["Request","Plan","Research","Brief"].map((label,i) =>
      '<li '+(i===current?'aria-current="step"':i<current?'class="done"':'')+'>'+
      '<span aria-hidden="true">'+(i<current?"&#10003;":i+1)+'</span>'+label+'</li>').join("")+'</ol>';
}

function activity(state) {
  const searches = state.searches || [];
  const found = searches.reduce((sum,s) => sum + s.rows, 0);
  const finished = state.stage === "complete";
  const reading = state.stage === "extract";
  const read = state.read ?? 0;
  const count = state.count ?? 0;
  const attempts = searches.length;
  const attemptStat = finished ? [attempts,attempts===1 ? "Search attempt" : "Search attempts"] :
    [attempts+" / 3","Searches done"];
  const stats = [attemptStat,[found,"Ads found"],
    finished ? [state.brief.evidence.length,"Matching ads"] : [read,"Ads analyzed"]];
  const metrics = '<div class="metrics activity">'+stats.map(([value,label]) =>
    '<div><strong>'+escapeText(value)+'</strong><small>'+label+'</small></div>').join("")+'</div>';
  const status = reading ? 'Analyzed '+read+' of '+count+' distinct ads' :
    state.stage === "render" ? "Putting the evidence together" :
    attempts === 0 ? "Running the first search" :
    attempts < 3 ? "Checking coverage and broadening the search if needed" : "Checking the final results";
  const meter = finished ? "" : '<div class="meter"><span class="live"></span><span id="phase">'+status+'</span>'+
    '<progress aria-labelledby="phase"'+(reading && count ? ' max="'+count+'" value="'+read+'"' : '')+'></progress></div>';
  const rows = searches.map((s,i) =>
    '<li><span class="attempt">'+(i+1)+'</span><div><strong>'+escapeText(s.keywords || s.title)+
    '</strong><small>'+escapeText(s.radius)+' km &middot; '+escapeText(s.new_ids)+' new ad IDs</small></div>'+
    '<b>'+escapeText(s.rows)+' found</b></li>').join("");
  return metrics + meter + (rows ? '<ol class="attempts" aria-label="Completed search attempts">'+rows+'</ol>' : "")+
    '<p class="muted hint">Adzuna can return the same ad more than once. Scout removes repeats and unusable ads before analysis.</p>';
}

function progress(state) {
  const headings = {intake:"Understanding the request",search:"Searching job listings",
    extract:"Analyzing job ads",render:"Preparing the brief",clarify:"Help Scout narrow it down",
    review:"Review your search plan",error:"Search interrupted"};
  const interactive = ["review","clarify","error"].includes(state.stage);
  let body = "";
  if (state.stage === "clarify") {
    body = '<label for="answer">'+escapeText(state.question)+'</label><input id="answer" required maxlength="1000" autocomplete="off">'+
      '<div class="actions"><button class="primary">Continue</button></div>';
  } else if (state.stage === "review") {
    const plan = state.plan;
    body = '<p>'+escapeText(plan.place)+', '+escapeText(state.country.toUpperCase())+' &middot; Scout starts within 5 km and expands to 15 km, then 30 km, only if more matches are needed.</p>'+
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
  } else if (state.stage === "intake") {
    body = '<p class="muted hint">Checking the role, location and any preferences you included.</p>';
  } else {
    body = activity(state);
  }
  const label = state.stage === "error" ? "Paused" : interactive ? "Your input needed" : "In progress";
  main.innerHTML = '<section class="card focus">'+steps(state.stage)+
    '<p class="eyebrow">'+(!interactive && state.stage === "intake"?'<span class="live"></span>':'')+label+
    '</p><h1>'+headings[state.stage]+'</h1><p class="muted">'+escapeText(stored[id])+'</p>'+
    (interactive ? '<form>'+body+'</form>' : body)+'</section>';
  if (interactive && hosted) hosted.promptCode(main.querySelector("form"));
  if (state.stage === "review") {
    if (hosted) $("#target").max = 20;
    const showBudget = () => {
      const pages = Math.min(12, Math.max(1, Math.ceil(Number($("#target").value)/20)));
      $("#budget").textContent = hosted ? "Demo limit of 20 target matches. One page per attempt." : "Up to "+pages+" page"+(pages===1?"":"s")+" per search. Larger targets use more API quota.";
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
  }
}
async function load(previous) {
  clearTimeout(timer);
  const nextId = location.hash.slice(1) || "dallas";
  if (id !== nextId) window.scrollTo(0,0);
  id = nextId;
  const number = ++requestNumber;
  try {
    let state;
    if (hosted) {
      state = await hosted.read(id,typeof previous === "string");
    } else {
      const response = await fetch("/run/"+encodeURIComponent(id));
      state = await response.json();
      if (!response.ok) throw Error(state.message);
    }
    if (number !== requestNumber) return;
    if (state.stage === "complete") {
      brief = state.brief;
      report("overview");
    } else if (["review","clarify","error"].includes(state.stage)) {
      progress(state);
    } else {
      // Leave unchanged content in place for screen readers and keyboard users.
      const snapshot = JSON.stringify({...state,checkpoint:undefined});
      if (snapshot !== previous) progress(state);
      timer = setTimeout(() => load(snapshot), hosted ? 180 : 950);
    }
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
      const res = hosted ? await hosted.download(id,choices[index]) : await fetch("/download/"+encodeURIComponent(id)+"/"+choices[index]);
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
    $("#view").innerHTML = '<section class="card">'+steps("complete")+'<h2>Search complete</h2>'+
      activity({stage:"complete", searches:brief.searches, brief})+
      '<p>'+escapeText(brief.summary)+'</p><details><summary>Full run notes</summary><ul>'+
      brief.notes.map(n=>'<li>'+escapeText(n)+'</li>').join("")+'</ul></details></section>';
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
      if (!["https:","http:"].includes(url.protocol)) return "";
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
