# Message queue backlog
Cause: queue_backlog
Status: current

## Symptoms
Consumer lag grows, queue depth passes its alert threshold, and consumers keep rebalancing.

## Diagnosis
Compare the produce rate with the consume rate. Check for stuck consumers and slow handlers.

## Fix
Scale out consumers, pause or throttle producers if needed, and fix the slow handler or poison message that stalls a partition.
