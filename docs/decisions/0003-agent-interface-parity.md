# 3. Share polling across interfaces

The CLI must work in automation with no desktop packages installed. Load
drivers lazily and use one polling implementation from the CLI and saved
profiles. Native shells communicate with the bundled bridge over a local
pipe. Keep OS-specific permission prompts and credential stores in their
respective adapters. Check mode changes, stop signals and failure codes
with tests/unit/agent/test_parity.py and the platform suites.
