# Orrin Gateway troubleshooting

## GW-1042 upstream refused

GW-1042 means the upstream service refused the connection. Check that the service is listening on the configured port.

If the port is open and GW-1042 continues, restart the health checker by running `orrinctl gateway health restart` on the affected node.

## GW-1048 upstream timeout

GW-1048 means the upstream service accepted the connection but did not answer within the read timeout. Raise the read timeout for that route or fix the slow endpoint.

## GW-2210 certificate expired

GW-2210 appears when the certificate presented to clients has expired. Upload a renewed certificate in the console and reload the listener.

Certificates uploaded through the console take effect within 5 minutes without a restart.

## Clearing the response cache

The response cache can serve stale data after a backend rollback. Clear it from the console under Routing, Cache, Purge all.

A full purge takes about 90 seconds on a three-node cluster.

## Collecting a support bundle

1. Open a shell on any gateway node.
2. Run `orrinctl support bundle --last 24h`.
3. Upload the archive from /tmp/orrin-bundle to the support portal.

Support bundles never include request bodies or API keys.
