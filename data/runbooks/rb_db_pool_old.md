# DB connections: restart procedure (2021)
Cause: db_pool_exhausted
Status: stale

## Symptoms
Applications cannot get database connections and requests hang.

## Fix
Restart the database server to clear connections, then raise max_connections on the database. This page was superseded by the newer pool runbook and is kept for history.
