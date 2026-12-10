# Data volume out of space
Cause: disk_full
Status: current

## Symptoms
Writes fail with "No space left on device". Databases stall on write-ahead log or checkpoint writes. Volume usage reads 100% while inode usage is low.

## Diagnosis
Check block usage per volume. Find the largest directories, such as backups, core dumps and old logs.

## Fix
Free space by deleting or moving old backups and rotated logs, then expand the volume. Resume stalled writers afterwards and confirm that checkpoints complete.
