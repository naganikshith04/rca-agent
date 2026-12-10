# Expired TLS certificate
Cause: cert_expired
Status: current

## Symptoms
TLS handshakes fail with certificate verify errors that mention expiry. Failures begin at an exact moment and affect every client of one endpoint.

## Diagnosis
Inspect the validity dates of the certificate served by the failing endpoint. Check why the renewal job did not run.

## Fix
Issue and deploy a new certificate, reload the terminating proxy, and repair the renewal automation and its alerting.
