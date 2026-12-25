#!/bin/bash
# Run every minute under an external job monitor that alerts on failure or silence.
set -euo pipefail
metrics=$(docker compose exec -T app python -m server.operations metrics)
printf '%s\n' "$metrics" | awk -v age="${MAX_QUEUE_SECONDS:-600}" '
{ print }
$1 ~ /^relaydesk_(cleanup|expire|dispatch_schedules|poll_mail)_age_seconds$/ {
    if (!seen[$1]++) loops++
}
$1 ~ /_age_seconds$/ && (NF != 2 || $2 !~ /^[0-9]+$/ || $2 > 120) { bad=1 }
/^relaydesk_oldest_seconds / && $2 > age { bad=1 }
/(_15m|emergency_unavailable|reviews_due|budget_warning|power_attention|overdue_schedules|approvals_due) / && $2 > 0 { bad=1 }
END { exit (bad || loops != 4) }'
