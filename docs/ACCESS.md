# Workspace access

Default development mode is for a trusted loopback machine. It uses one shared index with no login. Bind it only to 127.0.0.1. Start a protected instance using the following commands after migrating the database.

```sh
uv run --locked python -m app.access --database atlas_ai --output .atlas/access.json
ATLAS_MODE=protected ATLAS_ACCESS_FILE=.atlas/access.json uv run --locked --extra embeddings uvicorn app.main:app --host 127.0.0.1 --no-access-log
```

The first command creates a new file and prints two random keys once. Run it in a private terminal, store the keys in a password manager and keep them out of source control, screenshots and logs. Only the SHA-256 digests, database names and roles go into the file. The command refuses to overwrite an existing file. Replace or remove grants and restart the API to rotate or revoke credentials.

Use the key in the browser's unlock form or the HTTP Authorization header with the Bearer scheme. The React app keeps it in memory. Refresh or press Lock to clear it. A visitor can still see the public demo reports. Use TLS outside loopback. Disable proxy access logs that capture query strings or authorization headers.

| Capability | Reader | Editor |
| --- | --- | --- |
| Browse, search and read indexed sources | Yes | Yes |
| Ask questions and save or reopen shared workspace history | Yes | Yes |
| Preview and index documents | No | Yes |

For another workspace, provision a separate database, set POSTGRES_DB for that database when applying migrations, and generate a second grants file. Combine the two JSON arrays into one private access file. Each digest must be unique. The server selects a database from its own grant list. All members of one workspace share all its documents and history. Use separate deployments and restricted database credentials for independent trust domains. This is application-level isolation with a shared PostgreSQL service account. There is no per-document ACL, single sign-on, or individual history privacy.

Only the health route is public on the protected API. Missing or invalid configuration fails closed. Set ATLAS_MODE and ATLAS_ACCESS_FILE in the process environment. The local stdio MCP server disables document calls in protected mode. Keep the database, Ollama and local command-line clients private. Run tests and isolated evaluations in a separate local process without the protected service environment.

The API logs route templates, response status and duration. Use `--no-access-log` to avoid logging raw request targets. Never use live customer documents in the public benchmark reports.
