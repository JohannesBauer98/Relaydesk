
function formatCost(usd) {
  if (usd == null) return "—";
  return usd > 0 && usd < 0.0001 ? "<$0.0001" : "$" + usd.toFixed(4);
}
function requestCost(event) {
  const cost = event.details?.estimated_cost_usd;
  return cost ? cost.input + cost.output : null;
}
function runCost(events, requests) {
  const calls = events.filter((e) =>
    ["openai.completed", "openai.failed"].includes(e.action),
  );
  // Never present a partial total for interrupted or unpriced calls.
  if (!requests || calls.length !== requests) return null;
  const costs = calls.map(requestCost);
  return costs.includes(null) ? null : costs.reduce((sum, cost) => sum + cost, 0);
}

export { formatCost, requestCost, runCost };
