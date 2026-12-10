# Cache stampede
Cause: cache_stampede
Status: current

## Symptoms
A popular key expires and hundreds of requests recompute it at once. The database sees a burst of identical queries and latency spikes right after the expiry.

## Diagnosis
Check cache logs for many concurrent misses on one key and database logs for repeated identical queries.

## Fix
Enable request coalescing or a lock around recomputation, add jitter to expiry times, and pre-warm the hot key.
