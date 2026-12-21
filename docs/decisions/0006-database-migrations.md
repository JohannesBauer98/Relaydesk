# 6. Preserve repeatable migrations

Existing installations already run idempotent scripts on startup. Number
the scripts to expose order and keep the advisory lock and grants in the
migration job. The numbers express sequence only. A deployment reruns every
script. Future changes need a repeatable upgrade, a rollback description
and tests for fresh installation and retained data. Avoid destructive
changes until older clients and rollback images can tolerate them.
