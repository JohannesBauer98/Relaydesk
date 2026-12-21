# 5. Check actions at both boundaries

The server validates model responses before returning actions. The desktop
worker independently validates actions against local permissions and current
focus. Keep both checks even when they cover similar inputs. A worker can
lose its lease after a side effect. Stop further input, record uncertainty
and require inspection before retrying. Never add a generic execution
primitive to resolve a platform-specific limitation.
