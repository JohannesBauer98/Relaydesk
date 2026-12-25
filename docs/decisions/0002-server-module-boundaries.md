# 2. Group server changes by feature

Splitting all routes from all services at the repository root would still
require unrelated teams to edit common files. Keep schemas, request adapters
and services together by feature. Put shared locking queries in the owning
repository. Keep single-use SQL with its transaction when extraction adds
no reuse or clarity. The service that opens the transaction also owns its
audit writes. Register routers in apps/server/server/main.py.
