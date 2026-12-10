# Database connection pool exhaustion
Cause: db_pool_exhausted
Status: current

## Symptoms
Requests wait for a free connection and then time out. Application logs show the pool at its maximum with many waiters while the database server itself is mostly idle.

## Diagnosis
Compare active, idle and waiting counts in the pool log lines. Look for connections held for a long time by one thread, which indicates a leak. Check the database connection count: if it is far below its limit, the bottleneck is the client-side pool.

## Fix
Do not restart the database. Find and fix the code path that holds connections (missing close or long transactions), then raise the pool size cautiously and set a checkout timeout. Restart only the leaking application instances.
