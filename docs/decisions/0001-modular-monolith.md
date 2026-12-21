# 1. Keep one control plane

Queue admission, authorization and audit depend on a shared transaction.
Keep one FastAPI deployment and PostgreSQL database per organization.
Feature packages provide ownership without a distributed commit protocol.
The host broker and desktop worker stay separate because their machine
permissions and operating locations differ. Changes to the shared client
must pass tests for both processes.
