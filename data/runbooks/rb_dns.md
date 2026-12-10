# Name resolution failure
Cause: dns_failure
Status: current

## Symptoms
Calls to internal hostnames fail or time out in the connect phase. Logs show lookup errors, SERVFAIL, temporary failure in name resolution, or a resolver that does not answer.

## Diagnosis
Resolve a failing hostname from an affected pod. Check the health and restarts of the cluster DNS pods and the resolver configuration.

## Fix
Restore the DNS service (restart or scale the resolver pods), check upstream forwarders, and flush negative caches. Do not tune application timeouts.
