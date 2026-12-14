"use strict";

// Vercel has no shared local server. Each response includes the next encrypted checkpoint.
// Keep the demo code only in this page's memory. A refresh requires re-entry.
window.scoutHosted = (() => {
  let code = "";
  const key = id => "scout-step-" + id;
  const cached = id => JSON.parse(sessionStorage.getItem(key(id)) || "null");
  const defaults = () => JSON.parse(localStorage.getItem("scout-defaults") || "{}");
  const running = new Map();

  function promptCode(form) {
    if (code || form.querySelector("#demo-code")) return;
    form.querySelector(".actions").insertAdjacentHTML("beforebegin",
      '<label for="demo-code">Demo code</label><input id="demo-code" type="password" autocomplete="off" required maxlength="160">'+
      '<p class="muted hint">Only live searches need a code. Explore Dallas or Bangalore for free under Saved runs.</p>');
  }

  async function advance(payload) {
    const last = payload.id && cached(payload.id);
    if (payload.id && !last?.checkpoint) throw Error("Open this run in its original tab or start a new search.");
    const prefs = defaults();
    const response = await fetch("/api/step", {
      method:"POST", redirect:"error", cache:"no-store",
      headers:{"Content-Type":"application/json","X-Scout-Code":code},
      body:JSON.stringify({...payload,checkpoint:last?.checkpoint,defaults:prefs})
    });
    const state = await response.json().catch(() => ({}));
    if (response.status === 403) code = "";
    if (!response.ok || !state.id) throw Error(state.message || "Could not reach Scout. Retry in a moment.");
    if (last?.stage === "review" && state.stage === "search") {
      const {days,target,memory} = payload.answer;
      if (memory === "remember") prefs[last.country] = {days,target};
      if (memory === "forget") delete prefs[last.country];
      if (memory !== "once") localStorage.setItem("scout-defaults",JSON.stringify(prefs));
    }
    sessionStorage.setItem(key(state.id),JSON.stringify(state));
    return state;
  }

  async function send(payload,form) {
    const field = form.querySelector("#demo-code");
    if (field) code = field.value.trim();
    if (payload.stage === "error") payload = {id:payload.id,stage:"continue"};
    try {
      return await advance(payload);
    } catch (e) {
      promptCode(form);
      throw e;
    }
  }

  async function read(id,previous) {
    if (Object.hasOwn(samples,id)) {
      const res = await fetch("/"+id+".json");
      if (!res.ok) throw Error("Sample unavailable.");
      return {stage:"complete",brief:await res.json()};
    }
    const state = cached(id);
    if (!state) throw Error("Live searches are saved in their original browser tab.");
    if (!previous || !["search","extract","render"].includes(state.stage)) return state;
    if (!code) return {stage:"error",message:"Enter the demo code again to resume."};
    if (!running.has(id)) {
      running.set(id,advance({id,stage:"continue"}).catch(e => ({stage:"error",message:e.message}))
        .finally(() => running.delete(id)));
    }
    return running.get(id);
  }

  function download(id,ext) {
    if (Object.hasOwn(samples,id)) return fetch("/"+id+"."+ext);
    const state = cached(id);
    if (!state?.brief) return new Response(null,{status:404});
    return new Response(ext==="md" ? state.markdown : JSON.stringify(state.brief,null,2));
  }
  return {promptCode,send,read,download};
})();
