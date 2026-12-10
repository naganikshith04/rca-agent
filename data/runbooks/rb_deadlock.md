# Thread deadlock
Cause: thread_deadlock
Status: current

## Symptoms
Request threads block forever and the queue fills while CPU stays low. Thread dumps or database logs report a detected deadlock.

## Diagnosis
Take a thread dump and read the lock cycle. For databases, read the deadlock report for the two transactions.

## Fix
Restart the blocked instances, then enforce a consistent lock ordering or shorten the transactions involved.
