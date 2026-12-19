# Orrin Vault Agent FAQ

## What does the Vault Agent do?

It runs next to a service and renews that service's credentials before they expire.

## How often does it renew?

It renews when two thirds of the credential lifetime has passed.

## Where is its configuration?

In /etc/orrin/vault-agent.toml. The file must be readable only by the agent user.

## What if the Vault is sealed?

The agent keeps serving the last credentials it fetched and retries every 15 seconds.

## Does it cache secrets on disk?

No. Secrets are held in memory and are lost when the agent restarts.
