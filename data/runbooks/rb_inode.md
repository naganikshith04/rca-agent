# Filesystem inode exhaustion
Cause: inode_exhaustion
Status: current

## Symptoms
File creation fails with "no space left on device" although block usage is low. Inode usage reads 100%. Typical for directories holding millions of tiny files.

## Diagnosis
Compare block usage with inode usage per volume. Count files per directory under spool and cache paths.

## Fix
Delete the many small files (clean the spool or cache directory in batches), then add a cleanup job and consider a filesystem with more inodes. Adding blocks does not help.
