
const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const icon = (i) => (i ? `<i data-lucide="${i}" aria-hidden="true"></i>` : "");
const tile = (i, c = "") => `<span class="icon ${c}">${icon(i)}</span>`;
const tag = (text, c = "", i = "") =>
  `<span class="tag ${c}">${icon(i)}${esc(text)}</span>`;
const btn = (a, t, i = "", c = "") =>
  `<button type="button" class="${c}" data-action="${a}">${icon(i)}${esc(t)}</button>`;
const link = (route, t, i = "", c = "") =>
  `<a href="#${route}" class="button ${c}">${icon(i)}${esc(t)}</a>`;
const row = (i, t, s, action = "", color = "") =>
  `<div class="row">${tile(i, color)}<div><h3>${esc(t)}</h3><small>${esc(s)}</small></div>${action}</div>`;
const note = (t) => `<div class="note">${esc(t)}</div>`;
const textBlock = (t) => `<pre>${esc(t)}</pre>`;
const nameInput = (label = "Name", placeholder = "") =>
  `<label>${label}<input required name="name" maxlength="100" placeholder="${esc(placeholder)}"></label>`;
const check = (n, label, checked = false) =>
  `<label class="check"><input type="checkbox" name="${n}" ${checked ? "checked" : ""}>${esc(label)}</label>`;
const select = (n, label, options, selected = "") =>
  `<label>${label}<select name="${n}" required>${options.map(([v, t]) => `<option value="${esc(v)}" ${v === selected ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
const username = `<label>Username<input name="username" minlength="3" required autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="64"></label>`;
const password = (label = "Password", n = "password", isNew = false) =>
  `<label>${label}<input name="${n}" type="password" required autocomplete="${isNew ? "new-password" : "current-password"}" ${isNew ? "minlength=12" : ""} maxlength="128"></label>`;
const primary = (t) =>
  `<button type="submit" class="primary">${esc(t)}</button>`;

export { btn, check, esc, icon, link, nameInput, note, password, primary, row, select, tag, textBlock, tile, username };
