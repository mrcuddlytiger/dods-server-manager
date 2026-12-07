/* Settings page: tabs, unsaved-changes hint, map rotation builder, message-of-the-day editor. */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];

  // ---- tabs (the URL #hash picks the tab, so links from other pages still work) ----
  const panels = $$(".tabpanel"), buttons = $$(".tabs button");
  function show(id) {
    if (!panels.some(p => p.id === id)) id = "general";
    panels.forEach(p => p.classList.toggle("active", p.id === id));
    buttons.forEach(b => b.classList.toggle("active", b.dataset.tab === id));
    const panel = document.getElementById(id);
    $("#savebar").style.display = panel.hasAttribute("data-save") ? "" : "none";
  }
  function fromHash() {
    const id = decodeURIComponent(location.hash.slice(1));
    const target = id && document.getElementById(id);
    const panel = target && (target.classList.contains("tabpanel") ? target : target.closest(".tabpanel"));
    show(panel ? panel.id : "general");
    if (target && !target.classList.contains("tabpanel")) target.scrollIntoView();
  }
  buttons.forEach(b => b.addEventListener("click", () => { history.replaceState(null, "", "#" + b.dataset.tab); show(b.dataset.tab); }));
  window.addEventListener("hashchange", fromHash);
  fromHash();

  // ---- unsaved changes ----
  const bar = $("#savebar");
  document.addEventListener("input", (e) => { if (e.target.getAttribute && e.target.getAttribute("form") === "main") bar.classList.add("is-dirty"); });
  document.addEventListener("change", (e) => { if (e.target.getAttribute && e.target.getAttribute("form") === "main") bar.classList.add("is-dirty"); });
  $("#main").addEventListener("submit", () => { window.onbeforeunload = null; });
  window.addEventListener("beforeunload", (e) => { if (bar.classList.contains("is-dirty")) { e.preventDefault(); e.returnValue = ""; } });
  $("#main").addEventListener("submit", () => bar.classList.remove("is-dirty"));
  $$("form").forEach(f => { if (f.id !== "main") f.addEventListener("submit", () => bar.classList.remove("is-dirty")); });

  // ---- map rotation builder ----
  const data = JSON.parse($("#map-data").textContent);
  let cycle = data.cycle.slice();
  const list = $("#rotation-list"), add = $("#rotation-add"), hidden = $("#mapcycle");
  function renderMaps() {
    list.replaceChildren(...cycle.map((m, i) => {
      const li = document.createElement("li");
      const idx = document.createElement("span"); idx.className = "idx"; idx.textContent = i + 1;
      const name = document.createElement("span"); name.className = "name"; name.textContent = m;
      if (!data.installed.includes(m)) { const b = document.createElement("span"); b.className = "badge warn"; b.textContent = "not installed"; name.append(" ", b); }
      li.append(idx, name);
      [["↑", () => move(i, -1), "Move up", i === 0], ["↓", () => move(i, 1), "Move down", i === cycle.length - 1], ["✕", () => { cycle.splice(i, 1); change(); }, "Remove", false]].forEach(([t, fn, label, off]) => {
        const b = document.createElement("button"); b.type = "button"; b.className = "btn secondary small"; b.textContent = t; b.title = label; b.setAttribute("aria-label", label + " " + m); b.disabled = off; b.onclick = fn; li.append(b);
      });
      return li;
    }));
    if (!cycle.length) { const li = document.createElement("li"); li.textContent = "No maps yet. The starting map is used."; li.className = "sub"; list.append(li); }
    add.replaceChildren(...data.installed.filter(m => !cycle.includes(m)).map(m => new Option(m, m)));
    hidden.value = cycle.join("\n");
  }
  function move(i, d) { const j = i + d; if (j < 0 || j >= cycle.length) return; [cycle[i], cycle[j]] = [cycle[j], cycle[i]]; change(); }
  function change() { renderMaps(); bar.classList.add("is-dirty"); }
  $("#rotation-add-btn").onclick = () => { if (add.value) { cycle.push(add.value); change(); } };
  $("#rotation-all").onclick = () => { data.installed.forEach(m => { if (!cycle.includes(m)) cycle.push(m); }); change(); };
  $("#rotation-clear").onclick = () => { if (!cycle.length || confirm("Clear the whole rotation?")) { cycle = []; change(); } };
  renderMaps();

  // ---- message of the day ----
  const text = $("#motd-text"), preview = $("#motd-preview");
  const CSP = '<meta http-equiv="Content-Security-Policy" content="script-src \'none\'">';
  function renderPreview() {
    const v = text.value;
    const html = /<[a-z!\/]/i.test(v) ? v : "<pre style=\"font:14px Verdana,sans-serif;white-space:pre-wrap\">" + v.replace(/&/g, "&amp;").replace(/</g, "&lt;") + "</pre>";
    const dark = /<body|<html/i.test(v) ? "" : "<style>body{background:#222;color:#eee;font:14px Verdana,sans-serif;margin:10px}a{color:#9cf}</style>";
    preview.srcdoc = CSP + dark + html;
  }
  function wrap(open, close) {
    const s = text.selectionStart, e = text.selectionEnd, sel = text.value.slice(s, e) || "text";
    text.setRangeText(open + sel + close, s, e, "select"); text.focus(); text.dispatchEvent(new Event("input", { bubbles: true }));
  }
  function insert(str) { const s = text.selectionStart; text.setRangeText(str, s, text.selectionEnd, "end"); text.focus(); text.dispatchEvent(new Event("input", { bubbles: true })); }
  const esc = (s) => s.replace(/"/g, "&quot;");
  $$("#motd-tools [data-wrap]").forEach(b => b.onclick = () => wrap("<" + b.dataset.wrap + ">", "</" + b.dataset.wrap + ">"));
  $$("#motd-tools [data-insert]").forEach(b => b.onclick = () => insert(b.dataset.insert));
  $("#motd-tools [data-list]").onclick = () => {
    const s = text.selectionStart, e = text.selectionEnd, lines = (text.value.slice(s, e) || "First\nSecond\nThird").split("\n").filter(Boolean);
    text.setRangeText("<ul>\n" + lines.map(l => "  <li>" + l + "</li>").join("\n") + "\n</ul>", s, e, "select"); text.dispatchEvent(new Event("input", { bubbles: true }));
  };
  $("#motd-colorbtn").onclick = () => wrap('<font color="' + $("#motd-color").value + '">', "</font>");
  $("#motd-link").onclick = () => { const u = prompt("Web address (https://...)", "https://"); if (u && u !== "https://") wrap('<a href="' + esc(u) + '">', "</a>"); };
  $("#motd-img").onclick = () => { const u = prompt("Image web address (https://...)\nIt must be reachable from every player's PC.", "https://"); if (u && u !== "https://") insert('<img src="' + esc(u) + '" style="max-width:100%" alt="">'); };
  $("#motd-starter").onclick = () => {
    if (text.value.trim() && !confirm("Replace the current message with a template?")) return;
    text.value = '<html>\n<body style="background:#1c1f17;color:#e8e8dc;font-family:Verdana,sans-serif;margin:16px">\n<center>\n<h2>Welcome to our server!</h2>\n<p>Have fun and play fair.</p>\n</center>\n<hr>\n<ul>\n  <li>No cheating</li>\n  <li>Respect other players</li>\n  <li>Capture the flags!</li>\n</ul>\n</body>\n</html>';
    text.dispatchEvent(new Event("input", { bubbles: true }));
  };
  text.addEventListener("input", renderPreview);
  renderPreview();
})();
