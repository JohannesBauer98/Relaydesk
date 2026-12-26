import { $, dlg } from "../../components/dom.js";
import { esc, icon } from "../../components/markup.js";
import { closeModal, modal } from "../../components/modal.js";
import { endpoint } from "../../core/api.js";

const privacy = "The image may contain sensitive information. Opening it is recorded in the audit log.";
const caption = "Captured before the pause. The desktop may have changed.";

// Browsers can reuse an already decoded image within the same document even
// with no-store. Give each reveal a fresh URL for authorization and audit.
let read = 0;

export function previewPanel(id, computer) {
  return `<section class="approval-frame" data-run="${esc(id)}" aria-labelledby="frame-title">
    <div class="between">
      <h3 id="frame-title">${icon("image")}Last screenshot</h3>
      <div class="frame-controls flex" hidden>
        <button type="button" class="bare" id="hide-frame">${icon("eye-off")}Hide</button>
        <button type="button" class="bare" id="enlarge-frame" aria-haspopup="dialog">${icon("maximize-2")}Enlarge</button>
      </div>
    </div>
    <div class="frame-media">
      <div class="frame-cover">
        ${icon("image")}<strong>Screenshot from ${esc(computer)}</strong>
        <p role="status">${privacy}</p>
        <button type="button" id="show-frame">${icon("eye")}Show screenshot</button>
      </div>
    </div>
    <p class="frame-caption" hidden>${icon("info")}${caption}</p>
  </section>`;
}

export function discardPreview(id) {
  const panel = $(".approval-frame");
  if (panel?.dataset.run !== String(id)) return;
  if (dlg.querySelector(".approval-preview")) closeModal();
  panel.remove();
}

export function bindPreview() {
  // The dialog lives outside the routed view. Never leave a previous run in it.
  if (dlg.querySelector(".approval-preview")) closeModal();
  const panel = $(".approval-frame");
  if (!panel) return;
  const id = panel.dataset.run;
  const media = $(".frame-media");
  const cover = $(".frame-cover");
  const status = cover.querySelector("p");
  const controls = $(".frame-controls");
  const show = $("#show-frame");
  const enlarge = $("#enlarge-frame");
  const hide = $("#hide-frame");
  const note = $(".frame-caption");

  show.onclick = () => {
    // Retrieving the image is an audited read. Only a deliberate reveal starts one.
    const image = new Image();
    image.className = "approval-preview";
    image.alt = "Last screenshot before approval";
    image.hidden = true;
    media.append(image);
    show.disabled = true;
    status.textContent = "Loading screenshot…";
    controls.hidden = false;
    enlarge.hidden = true;
    hide.focus({ preventScroll: true });

    image.onload = () => {
      if (!image.isConnected) return;
      image.hidden = enlarge.hidden = note.hidden = false;
      cover.hidden = true;
    };
    image.onerror = () => {
      if (!image.isConnected) return;
      image.remove();
      status.textContent = "Screenshot unavailable. Reject the request if you cannot verify the proposal.";
      show.disabled = false;
      if (document.activeElement === hide) show.focus({ preventScroll: true });
      controls.hidden = true;
    };
    image.src = endpoint(`/runs/${id}/approval/preview?read=${++read}`);
  };

  hide.onclick = () => {
    media.querySelector("img")?.remove();
    controls.hidden = note.hidden = true;
    cover.hidden = show.disabled = false;
    status.textContent = privacy;
    show.focus({ preventScroll: true });
  };

  enlarge.onclick = () => {
    const image = media.querySelector("img");
    // Move the decoded image so enlarging and closing never repeat the request.
    modal("Last screenshot · Run #" + id, `<p>${caption}</p>
      <button type="button" class="bare" id="frame-zoom" aria-pressed="false">${icon("zoom-in")}Actual size</button>
      <div class="frame-zoom" tabindex="0" role="region" aria-label="Screenshot"></div>`);
    const zoom = $("#frame-zoom");
    const viewport = $(".frame-zoom");
    viewport.append(image);
    zoom.onclick = () => {
      const actual = viewport.classList.toggle("actual");
      zoom.setAttribute("aria-pressed", String(actual));
    };
    dlg.addEventListener("close", () => {
      if (media.isConnected && !note.hidden) media.append(image);
    }, { once: true });
  };
}
