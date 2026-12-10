# Memory leak and OOM kill
Cause: memory_leak_oom
Status: current

## Symptoms
Heap usage climbs and stays high after garbage collection. Long GC pauses raise latency. Containers are terminated with OOMKilled and restart repeatedly.

## Diagnosis
Plot memory per instance over time. Take a heap dump before the next restart and look for growing collections.

## Fix
Restart the affected instances to restore service, raise the memory limit only as a stop-gap, and fix the leak found in the heap dump.
