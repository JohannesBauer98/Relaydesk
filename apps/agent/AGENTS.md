# Agent changes

Start at agent/cli/commands.py for CLI behavior or agent/bridge.py for native commands.
Keep GUI imports lazy. Validate targets, focus and permissions locally and
honor lease loss. Run make test-agent and update parity tests and the README
matrix for capability changes. Never test on a live session in CI.
