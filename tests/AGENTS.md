# Tests changes

Use synthetic data and mocked network boundaries. Keep fast Python checks
discoverable as test_*.py. Reserve Compose tests for scripts/checks/integration.sh
and the disposable project it creates. Cover allowed, denied and interrupted
paths. Use make check, make test-ui and make integration as appropriate.
