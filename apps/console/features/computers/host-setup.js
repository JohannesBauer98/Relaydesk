import { dlg } from "../../components/dom.js";
import { esc, icon, select } from "../../components/markup.js";
import { closeModal, modal } from "../../components/modal.js";
import { secretField } from "../../components/secret.js";
import { guides, hostExample, providers } from "./providers.js";

function tokenStep(token) {
  return `<h3>Save the host token</h3>
    ${token ? secretField("Host token", token) :
      "<p>Use your existing host token. If you lost it, choose Edit → More actions → Rotate token and replace the old token on the host.</p>"}
    <p>Save the value in <code>host.token</code> so only the host agent account can read it.
    On macOS or Linux, run <code>chmod 600 host.token</code>. Keep both host.token and host.json out of source control.</p>
    <h3>Choose an always-on host</h3>
    <p>Run the agent where it can reach the machines. A host cannot wake itself.
    For local hypervisors, install it on the hypervisor computer. For cloud or LAN access,
    use separate hosts and service accounts for each trust boundary.</p>
    <details><summary>Registration and capacity</summary>
    <p>As an administrator, open Computers → Add host. Set the limits and create a token.
    Begin with one disposable target, one concurrent start and no automatic idle action.</p></details>`;
}

function copyBlock(id, label, content = "") {
  return `<div class="host-file">
    <div class="between"><strong>${label}</strong><small role="status"></small>
      <button type="button" class="bare" aria-label="Copy ${label}">${icon("copy")}Copy</button>
    </div><pre id="${id}">${esc(content)}</pre></div>`;
}

function providerStep(provider) {
  return `${select("example", "Power provider", Object.entries(providers), provider)}
    <div class="host-columns">
      <div aria-live="polite">
        <h3>Before you start</h3><p id="host-requirements"></p>
        <h3>Supported actions</h3><p id="host-operations"></p>
        <p class="note" id="host-limit"></p>
      </div>
      <div>${copyBlock("host-example", "host.json")}
        <small>Replace the sample identifiers and save as host.json beside host.token.
        Select your target key (here “<span class="host-key"></span>”) when linking the computer.</small>
      </div>
    </div>
    <details><summary>Credentials and host security</summary>
      <p>Keep provider secrets on the host. Set named environment variables in the service manager.
      Never enter secrets in JSON, the console or command arguments. Child processes inherit the environment, so isolate service accounts.</p>
      <p>Use a trusted working directory and PATH. Install only the required CLI tools.
      No Python provider packages are needed. Protect host.json against unauthorized edits.</p>
      <p>For HTTPS providers, enter the hostname without a scheme, port or path.
      Certificates use system trust or a local PEM bundle specified by <code>ca_file</code>.</p>
    </details>
    <details><summary>Multiple targets and action limits</summary>
      <p>Add only the machines this host manages under <code>targets</code>. You can mix providers.
      Give each target a unique ASCII key starting with a letter or digit. Use only letters, digits, dots,
      underscores and hyphens. Quote all IDs, including Proxmox VMIDs.</p>
      <p>Set a nonempty <code>actions</code> list to limit operations locally. The console cannot override it.
      Omit the list to let policies choose any supported action.</p>
    </details>`;
}

function startStep() {
  const command = `python3 -m host --url ${location.origin} --token-file host.token --config host.json`;
  return `<h3>Start the host agent</h3>
    <p>Run from the repository root. For remote hosts, use a reachable HTTPS server URL.
    On Windows, use your Python launcher.</p>
    ${copyBlock("host-command", "Terminal command", command)}
    <p>Run one process per token. Restart it after editing host.json.</p>
    <h3>Verify the target</h3>
    <p>Open Computers → Host agents → Edit → More actions → View details. Only configured targets appear.
    Check each machine’s identity and power state in the provider before linking.</p>
    <h3>Link the desktop agent</h3>
    <p>Register the worker inside the guest or on the physical machine. Under Computers → Desktop agents → Edit → Power management,
    select the host and target (for example, <strong class="host-key"></strong>). Never register a machine twice, even on different hosts.
    Unlink it before changing its identity or reusing its ID.</p>
    <p class="note">Test one disposable machine with one concurrent start. Wait for a run to reach a ready worker
    before enabling idle actions on dedicated machines. Stopping or suspending can interrupt users. Cloud starts can cost money.</p>
    <details><summary>Timeouts, readiness and scaling</summary>
      <p>Accepted requests do not guarantee readiness. Operations can finish after a timeout.
      Check the actual provider state before retrying. Measure polling latency and API quotas before expanding inventory.
      Cloud CLI launches and vCenter sessions can be expensive.</p>
      <p>Offline tests simulate CLIs, sockets and management APIs. Verify live compatibility on each installation.</p>
    </details>
    <details><summary>Manage, rotate or remove a host</summary>
      <p>In Host agents → Edit, adjust limits or use More actions to reopen Setup guide, enable or disable the host,
      or rotate its token. Replace the local token after rotation.</p>
      <p>Unlink all computers in Edit → Power management. On the host, choose Edit → More actions → Delete
      and confirm Delete host. This revokes the token. Stop the local agent separately.</p>
    </details>`;
}

function bindCopy(block) {
  const pre = block.querySelector("pre");
  const status = block.querySelector("small");
  block.querySelector("button").onclick = async () => {
    const text = pre.textContent;
    try {
      await navigator.clipboard.writeText(text);
      if (pre.textContent === text) status.textContent = "Copied.";
    } catch {
      if (!pre.isConnected || pre.textContent !== text || !pre.getClientRects().length) return;
      const range = document.createRange();
      range.selectNodeContents(pre);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      status.textContent = "Copy the selection manually.";
    }
  };
}

function updateProvider(id) {
  const { setup, operations, key, config } = guides[id];
  const format = text => esc(text).replace(/`([^`]+)`/g, "<code>$1</code>");
  dlg.querySelector("#host-requirements").innerHTML = format(setup);
  dlg.querySelector("#host-operations").innerHTML = format(operations);
  dlg.querySelector("#host-limit").textContent = config.actions
    ? `This example allows only ${config.actions.join(" and ")}.`
    : "This example allows all supported actions.";
  for (const el of dlg.querySelectorAll(".host-key")) el.textContent = key;
  const example = dlg.querySelector("#host-example");
  example.parentElement.querySelector("small").textContent = "";
  example.innerHTML = esc(JSON.stringify(hostExample(id), null, 2))
    .replace(/&quot;[^&]*?&quot;(:?)/g, (text, colon) =>
      `<span class="${colon ? "json-key" : "json-value"}">${text}</span>`);
}

export function hostSetup(token, provider = "parallels") {
  const labels = ["Host token", "Provider", "Start & link"];
  const steps = labels.map((label, i) =>
    `<button type="button" data-step="${i}"><b>${i + 1}</b>${esc(label)}</button>`).join("");
  modal(token ? "Connect host agent" : "Host setup", `<div class="host-setup">
    <div class="host-steps" role="group" aria-label="Setup steps">${steps}</div>
    <section hidden>${tokenStep(token)}</section>
    <section hidden>${providerStep(provider)}</section>
    <section hidden>${startStep()}</section>
    <div class="between host-footer">
      <button type="button" class="host-back">Back</button>
      <button type="button" class="primary host-next"></button>
    </div></div>`);
  const picker = dlg.querySelector("[name=example]");
  picker.onchange = () => updateProvider(picker.value);
  updateProvider(picker.value);
  dlg.querySelectorAll(".host-file").forEach(bindCopy);
  const buttons = dlg.querySelectorAll("[data-step]");
  const panels = dlg.querySelectorAll(".host-setup > section");
  const back = dlg.querySelector(".host-back");
  const next = dlg.querySelector(".host-next");
  function show(step) {
    panels.forEach((panel, i) => panel.hidden = i !== step);
    buttons.forEach((button, i) => {
      if (i === step) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
    });
    back.disabled = step === 0;
    back.onclick = () => show(step - 1);
    const last = step === labels.length - 1;
    next.textContent = last ? "Done" : step === 0 ? "Configure provider →" : "Start & link →";
    next.onclick = last ? closeModal : () => show(step + 1);
    buttons[step].focus();
    dlg.scrollTop = 0;
  }
  buttons.forEach((button, i) => button.onclick = () => show(i));
  show(token ? 0 : 1);
  if (token) window.dispatchEvent(new Event("relaydesk:refresh"));
}
