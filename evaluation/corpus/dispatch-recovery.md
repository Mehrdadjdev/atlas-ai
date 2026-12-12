# Notification dispatcher runbook

When the dispatcher reports ROUTE418, switch delivery to the secondary route.

After the primary route recovers, send a test notification before switching delivery back.

Delivery receipts remain available for 48 hours.

The dispatcher sends a heartbeat every 20 seconds.
