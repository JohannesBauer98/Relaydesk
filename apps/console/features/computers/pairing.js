import { esc, textBlock } from "../../components/markup.js";

function pairing(a, expanded = true) {
  const py =
    a.platform === "windows"
      ? ".venv-agent\\Scripts\\python.exe"
      : ".venv-agent/bin/python";
  const tokenPath =
    a.platform === "windows"
      ? ".relaydesk\\agent.token"
      : ".relaydesk/agent.token";
  const base = `${py} -m agent`;
  const command = `${base} --url ${location.origin} --token-file ${tokenPath}`;
  return `<hr><details class="pairing" ${expanded ? "open" : ""}>
    <summary>Connect ${esc(a.name)}</summary>
    <p>Use one agent per unlocked ${a.platform === "linux" ? "X11 " : ""}session with a standard account. For remote computers replace <code>${esc(location.origin)}</code> with the server’s HTTPS address.</p>
    <p>Check the queue before starting. Jobs can begin immediately and send screenshots to OpenAI.</p>
    <h3>Desktop app</h3>
    <ol>
      <li>Install Relaydesk Agent. For a source ZIP, follow <code>apps/agent/native/README.md</code>.</li>
      <li>Enter <code>${esc(location.origin)}</code> and the one-time token. Choose <b>Selected apps</b> and click <b>Verify and save</b>.</li>
      <li>In <b>App access</b>, allow only the apps you need. Click <b>Start agent</b>.</li>
    </ol>
    <h3>Command line</h3>
    <p>Follow <code>apps/agent/README.md</code>. Save the token in <code>${esc(tokenPath)}</code>.${a.platform === "windows" ? " Restrict file access to the agent account." : " Run <code>chmod 600 " + tokenPath + "</code>."} Choose one mode.</p>
    <details>
      <summary>Selected apps</summary>
      <p>List supported apps, then repeat --allow-app for each exact path.</p>
      ${textBlock(base + " --managed-apps --list-desktop-apps")}
      ${textBlock(command + ' --managed-apps --allow-app "PATH"')}
    </details>
    <details>
      <summary>Full desktop access</summary>
      <p>Use a dedicated, unlocked ${a.platform === "linux" ? "X11 " : ""}session. <strong>OpenAI receives screenshots of the entire screen.</strong></p>
      <p>Computer Use controls the desktop directly. In the desktop app, choose Full desktop access and Verify and save. Changing modes clears local app permissions.</p>
      ${textBlock(command + " --desktop")}
    </details>
  </details>`;
}

export { pairing };
