import { esc, row, tag } from "./markup.js";

const titlebar = (title, desc, actions = "") =>
  `<div class="toolbar"><div><h1>${esc(title)}</h1><p>${esc(desc)}</p></div><div class="buttons">${actions}</div></div>`;
const list = (rows) => `<div class="list">${rows}</div>`;
const empty = (iconName, title, text) => list(row(iconName, title, text));
const joined = (items) => items.join(" · ");
const details = (items) =>
  `<dl>${items.map(([t, v, id]) => `<dt>${esc(t)}</dt><dd${id ? ` id="${esc(id)}"` : ""}>${esc(v)}</dd>`).join("")}</dl>`;
const onOff = (status, yes = "Enabled", no = "Disabled") =>
  tag(status ? yes : no, status ? "green" : "");

export { details, empty, joined, list, onOff, titlebar };
