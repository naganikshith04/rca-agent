# Upstream timeout cascade
Cause: upstream_timeout_cascade
Status: current

## Symptoms
One dependency answers slowly. Callers time out, retry, and open circuit breakers, which spreads load and errors to other services.

## Diagnosis
Find the slowest dependency by latency. Check retry counts and whether breakers opened.

## Fix
Shed load toward the slow dependency, lower retry counts, keep breakers open until it recovers, and scale or repair the dependency itself.
