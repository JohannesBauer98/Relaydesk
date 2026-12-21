# Server changes

Start at main.py for router registration and lifespan. Keep permission checks
at the route boundary. Preserve row locks, audit writes and transaction scope
when moving SQL. Release database connections before inference. Exercise
denials and rollback with make test-server and make integration.
