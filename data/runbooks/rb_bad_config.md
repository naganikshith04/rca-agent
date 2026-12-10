# Faulty configuration after deploy
Cause: bad_deploy_config
Status: current

## Symptoms
A service crash-loops or misbehaves right after a rollout. Logs mention missing or invalid settings, unknown keys, or endpoints that point at another environment.

## Diagnosis
Diff the configuration bundle of the new revision against the previous one. Check that environment variables and URLs match the target environment.

## Fix
Roll back to the previous revision, correct the configuration, validate it in staging, and roll out again.
