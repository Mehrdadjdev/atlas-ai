# Orrin Gateway administration guide

This guide covers request limits, timeouts and routine maintenance for Orrin Gateway 3.

## Sandbox tier

The limit is 40 requests per minute for each API key.

Burst traffic is rejected on this tier.

## Production tier

The limit is 600 requests per minute for each API key.

Bursts of up to 900 requests are accepted for 10 seconds.

## Timeouts

| Setting | Default | Maximum |
| --- | --- | --- |
| Connect timeout | 5 seconds | 30 seconds |
| Read timeout | 60 seconds | 300 seconds |
| Idle keep-alive | 75 seconds | 600 seconds |

## Reloading routes

Route changes are not applied until the routing table is reloaded. Reload it with the following command.

```sh
orrinctl gateway reload --routes
```

## Draining a node

Before maintenance, take these steps in order.

1. Mark the node as draining in the console.
2. Wait until active connections fall to zero.
3. Stop the gateway service.

## Access logs

Gateway access logs are written to /var/log/orrin/gateway/access.log and rotated every day at 02:00 UTC.

Rotated Gateway access logs are compressed and removed after 14 days.
