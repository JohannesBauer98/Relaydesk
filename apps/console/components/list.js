import { esc, icon, row, tag } from "./markup.js";

const titlebar = (title, desc, actions = "", badge = "") => {
  const heading = `<h1>${esc(title)}</h1>`;
  return `<div class="toolbar"><div>${badge ? `<div class="flex">${heading}${badge}</div>` : heading}${desc ? `<p>${esc(desc)}</p>` : ""}</div><div class="buttons">${actions}</div></div>`;
};
const list = (rows) => `<div class="list">${rows}</div>`;
const empty = (iconName, title, text) => list(row(iconName, title, text));
const joined = (items) => items.join(" · ");
const details = (items) =>
  `<dl>${items.map(([t, v, id, image]) => `<dt>${esc(t)}</dt><dd${id ? ` id="${esc(id)}"` : ""}>${icon(image)}${esc(v)}</dd>`).join("")}</dl>`;
const onOff = (status, yes = "Enabled", no = "Disabled") =>
  tag(status ? yes : no, status ? "green" : "");

export { details, empty, joined, list, onOff, titlebar };
