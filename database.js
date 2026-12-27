/* Connects the Rig Locator page to the Python program.
   The page saves its lists with localStorage. For those lists, this file sends them to the database instead. */
(() => {
const LISTS = {
  "rigLocator.wells.v1": "wells",
  "rigLocator.contacts.v1": "contacts",
  "rigLocator.places.v1": "places",
  "rigLocator.destMemory.v1": "destinations",
  "rigLocator.missingWells.v1": "missing",
  "rigLocator.wellListChecks.v1": "checks",
};
const text = {}, version = {}, waiting = new Set(), problems = {};
let sending = false, stopped = false;
for (const [name, s] of Object.entries(SAVED_DATA)){
  version[name] = s.version;
  text[name] = s.value === null ? null : JSON.stringify(s.value);
}

const real = {get: Storage.prototype.getItem, set: Storage.prototype.setItem, remove: Storage.prototype.removeItem};
const listOf = (store, key) => store === localStorage ? LISTS[key] : undefined;
Storage.prototype.getItem = function(key){ const n = listOf(this, key); return n ? text[n] : real.get.call(this, key); };
Storage.prototype.setItem = function(key, value){ const n = listOf(this, key); n ? change(n, String(value)) : real.set.call(this, key, value); };
Storage.prototype.removeItem = function(key){ const n = listOf(this, key); n ? change(n, null) : real.remove.call(this, key); };

function change(name, value){
  if (text[name] === value) return;
  text[name] = value; waiting.add(name);
  setTimeout(send, 0);   // several changes in a row are sent once
}
async function api(path, options){
  const r = await fetch(path, options), body = await r.json();
  if (!r.ok) throw Object.assign(new Error(body.error), {status: r.status});
  return body;
}
const post = (path, json) => api(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: json});
async function send(){
  if (sending || stopped) return;
  sending = true;
  while (waiting.size && !stopped){
    const name = [...waiting][0], value = text[name];
    waiting.delete(name);
    try{
      version[name] = (await post("/api/save/" + name, `{"version":${version[name]},"value":${value}}`)).version;
      delete problems[name]; delete problems.offline;
    }catch(e){
      if (e.status === 409){
        stopped = true;
        problems.offline = "The Rig Locator was changed in another tab. Reload this page to continue. Your last change here wasn't saved.";
      } else if (e.status) problems[name] = "Your last change wasn't saved. " + e.message;
      else {
        waiting.add(name);
        problems.offline = "Not saved yet: the Rig Locator program isn't running. Start it again and leave this page open. It will save by itself.";
        setTimeout(send, 3000); showProblem(); break;
      }
    }
    showProblem();
  }
  sending = false;
}
function showProblem(){
  let el = document.getElementById("dbProblem");
  const t = problems.offline || Object.values(problems)[0] || "";
  if (!el){
    if (!t) return;
    el = document.createElement("div"); el.id = "dbProblem"; el.className = "err"; el.setAttribute("role", "alert");
    el.style.cssText = "position:fixed;left:50%;bottom:20px;transform:translateX(-50%);z-index:99;max-width:min(640px,92vw)";
    document.body.append(el);
  }
  el.textContent = t; el.classList.toggle("hidden", !t);
}
addEventListener("beforeunload", e => { if (!stopped && (waiting.size || sending)) e.preventDefault(); });

/* ---------- saved loading lists ---------- */
let reopened = false, listJob = Promise.resolve();
const HEAD = ["SL No", "Vehicle No", "Load No", "Date", "Loading Point", "Unloading Point", "Destination"];
const FIELDS = ["sl", "veh", "load", "date", "lp", "up", "dest"];

function keepLoadingList(){
  const days = ROWS.map(r => dateKey(r.date)).filter(d => /^\d{4}-\d\d-\d\d$/.test(d));
  const count = d => days.filter(x => x === d).length;
  const date = [...new Set(days)].sort((a, b) => count(b) - count(a))[0] || today();
  const rows = ROWS.map(r => {
    const c = contactFor(r.up), w = r.wid && WELLS[r.wid];
    return {...r, field: w ? w[4] : "", contact: c ? c[1].join("; ") : ""};
  });
  const body = JSON.stringify({name: LAST_NAME || "Loading list", date, rows});
  listJob = listJob.then(() => post("/api/loading-lists", body)).then(() => { delete problems.list; showProblem(); drawLists(); })
    .catch(e => { problems.list = "This loading list wasn't saved in the database. " + (e.status ? e.message : "The Rig Locator program isn't running."); showProblem(); });
}
async function openList(id){
  const L = await api("/api/loading-lists/" + id);
  LAST_NAME = L.name; reopened = true;
  processLoading([HEAD, ...L.rows.map(r => FIELDS.map(f => r[f] ?? ""))]);
  document.getElementById("results").scrollIntoView({block: "start"});
}
async function drawLists(){
  const box = document.getElementById("savedLists"); if (box.classList.contains("hidden")) return;
  const all = await api("/api/loading-lists");
  box.innerHTML = all.length ? all.map(l => `<div class="loaded"><b>${esc(l.list_date.split("-").reverse().join("/"))}</b>
      <span>${esc(l.name)} · ${l.trucks} trucks${l.missing ? ` · ${l.missing} not in well list` : ""}</span><div class="grow"></div>
      <button class="btn small" data-open="${l.id}">Open</button><button class="btn small ghost" data-remove="${l.id}">Remove</button></div>`).join("")
    : `<div class="hint">No loading lists saved yet. Each list you load is saved here.</div>`;
}

/* Runs after the page's own code */
window.rigLocatorReady = () => {
  const original = processLoading;
  processLoading = rows => {
    if (rows !== LAST_RAW && rows[0] !== HEAD) reopened = false;
    original(rows);
    if (!reopened) keepLoadingList();   // an old list keeps the locations it had on its day
  };
  const seg = document.getElementById("inSeg"), button = document.createElement("button"), box = document.createElement("div");
  button.className = "btn small"; button.id = "savedListsBtn"; button.innerHTML = ICON("list") + "Saved lists";
  box.id = "savedLists"; box.className = "hidden"; box.style.cssText = "max-height:320px;overflow:auto;padding-bottom:12px";
  seg.before(button); seg.closest(".ph").after(box);
  const failed = e => toast(e.status ? e.message : "The Rig Locator program isn't running");
  button.onclick = () => { box.classList.toggle("hidden"); drawLists().catch(failed); };
  box.onclick = async e => {
    const b = e.target.closest("button"); if (!b) return;
    try{
      if (b.dataset.open) await openList(b.dataset.open);
      else if (!b.dataset.sure){ b.dataset.sure = "1"; b.textContent = "Click again to remove"; }
      else { await api("/api/loading-lists/" + b.dataset.remove, {method: "DELETE"}); await drawLists(); }
    }catch(err){ failed(err); }
  };
};
})();
