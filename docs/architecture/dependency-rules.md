# Dependency rules

The server, host and desktop agent are independent Python entry points.
Only the two outbound processes may import relaydesk_client. Keep that
package independent of all three processes and GUI packages. All processes
may import the standard-library-only relaydesk_diagnostics package. It must
remain independent of application code, credentials and network clients.

Server main wires routers and periodic jobs. Control routes parse inputs
and enforce dependencies, then delegate to services. Services preserve
transaction boundaries. Extract reusable queries into the owning repository
and pass a connection explicitly. The workflow repository owns row locks.
Worker routes authenticate against the same connection used for a claim.
Keep external model calls outside the transaction.

Browser app.js owns startup and navigation events. The router selects views.
Feature code can use core state, API calls and components. Core and shared
components cannot import features. Session expiry and refresh requests are
handled at startup through the relaydesk:unauthorized and relaydesk:refresh
events. Keep external data escaped when constructing HTML.

Run `make test-architecture`. Python checks inspect imports, eager import cycles
and direct SQL access in extracted control routes. Lazy imports still undergo
package boundary checks. The browser check links local ES modules, rejects
cycles and detects unreachable modules. It excludes the vendored icon script.
These checks do not prove authorization or sandboxing. Exercise those paths
in the relevant fixture tests.
