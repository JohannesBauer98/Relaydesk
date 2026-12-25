# One minute in Relaydesk

Maya asks the Finance workspace to check invoice INV-2048. Leo reviews the proposal. This walkthrough uses [synthetic console data](../../tests/e2e/approvals.cjs). No accounts, API key or payment service are needed to follow along.

## 1. Separate preparation from approval

The worker reads an invoice. A second task describes the proposed payment to Sample Ltd. **Simulation only** creates a local receipt upon approval. In a live setup, keep preparation read-only.

![Workflow editor with reviewer assignment, timeout and simulation settings](../review/approvals/after.png)

## 2. Check the proposal

Leo opens **Approvals → Before action** and selects Maya's request. Compare the proposal against the purchase order before opening the decision dialog.

![Assigned approval in the Finance inbox](../review/approvals/inbox.png)

The expected amount is **EUR 4,820.00**, the purchase order is **PO-391** and the account ends in **7812**. If the beneficiary or amount differs, reject the request and explain why.

![The review screen shows the proposal, instructions and computer](../review/approvals/request.png)

## 3. Verify what happened

Leo approves the matching request. Find **SIM-1** and the decision in the timeline. This receipt confirms a simulation. No money moved.

![Simulation receipt and decision timeline](../review/approvals/audit.png)

[Configure your own approval](approvals.md) · [Install Relaydesk](../../README.md#install-the-server)
