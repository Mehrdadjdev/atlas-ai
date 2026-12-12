# Import worker recovery

When the import worker reports ATLAS402, pause the import queue before restarting the worker.

After the worker is healthy, resume the import queue and verify that the backlog decreases.

# Retention

Failed imports are retained for seven days.
