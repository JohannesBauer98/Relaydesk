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
  const command = `${py} -m agent --url ${location.origin} --token-file ${tokenPath}`;
  return `<hr><details class="pairing" ${expanded ? "open" : ""}>
    <summary>Connect ${esc(a.name)}</summary>
    <ol>
      <li>Install the worker on this computer using <code>src/agent/README.md</code>.</li>
      <li>Save the token in <code>${esc(tokenPath)}</code>. Only the worker account should have access.</li>
      <li>Choose one desktop command below from the project directory. For remote computers, use the server’s HTTPS URL.</li>
    </ol>
    <details>
      <summary>Managed desktop apps</summary>
      <p>Choose apps locally in Relaydesk Agent → App access. For the CLI, run --managed-apps --list-desktop-apps first. Repeat --allow-app with each required path.</p>
      ${textBlock(command + ' --managed-apps --allow-app "PATH"')}
    </details>
    <details>
      <summary>Desktop apps</summary>
      <p>Use a dedicated, unlocked ${a.platform === "linux" ? "X11 " : ""}session. <strong>OpenAI receives screenshots of the entire screen.</strong></p>
      <p>Computer Use controls the desktop directly. Use managed mode for app restrictions.</p>
      ${textBlock(command + " --desktop")}
    </details>
  </details>`;
}

export { pairing };
