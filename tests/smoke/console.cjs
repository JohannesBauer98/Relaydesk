/**
 * Isolated Chrome smoke test. All requests are intercepted in memory.
 * See docs/development/ui-tests.md for setup. Do not send test credentials to a server.
 */
const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");
const runHistory = require("../e2e/runHistory.cjs");
const managedApps = require("../e2e/managedApps.cjs");
const appPermissions = require("../e2e/appPermissions.cjs");
const smoke = require("../e2e/smoke.cjs");
(async () => {
  const chrome = await chromium.launch({ channel: "chrome", headless: true });
  const browser = require("./coverage.cjs").measure(chrome);
  try {
    await require("../e2e/responsiveControls.cjs")(browser);
    await require("../e2e/creationRaces.cjs")(browser);
    await require("../e2e/versionRaces.cjs")(browser);
    await require("../e2e/historyRefresh.cjs")(browser);
    await require("../e2e/draftValidation.cjs")(browser);
    await require("../e2e/accountBoundaries.cjs")(browser);
    await require("../e2e/computerBoundaries.cjs")(browser);
    await require("../e2e/triggerBoundaries.cjs")(browser);
    await require("../e2e/polling.cjs")(browser);
    await require("../e2e/runLookup.cjs")(browser);
    await require("../e2e/runFailure.cjs")(browser);
    await require("../e2e/retryRun.cjs")(browser);
    await require("../e2e/auditPaging.cjs")(browser);
    await require("../e2e/workflowBoundaries.cjs")(browser);
    await require("../e2e/commandContracts.cjs")(browser);
    await require("../e2e/approvalInbox.cjs")(browser);
    await require("../e2e/approvalPreview.cjs")(browser);
    await require("../e2e/sessionBoundaries.cjs")(browser);
    await require("../e2e/accessDenials.cjs")(browser);
    await require("../e2e/hostGuide.cjs")(browser);
    await require("../e2e/sso.cjs")(browser);
    await require("../e2e/mfaLogin.cjs")(browser);
    await require("../e2e/mfaSettings.cjs")(browser);
    await require("../e2e/identity.cjs")(browser);
    await require("../e2e/versions.cjs")(browser);
    await require("../e2e/readiness.cjs")(browser);
    await require("../e2e/workspaces.cjs")(browser);
    await require("../e2e/downloads.cjs")(browser);
    await require("../e2e/recovery.cjs")(browser);
    await runHistory(browser);
    await managedApps(browser);
    await appPermissions(browser);
    await require("../e2e/workflowCreation.cjs")(browser);
    await require("../e2e/workflowSteps.cjs")(browser);
    await smoke(browser);
    await require("../e2e/approvals.cjs")(browser);
    await require("../e2e/website.cjs")(chrome);
    await browser.report();
  } finally {
    await chrome.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
