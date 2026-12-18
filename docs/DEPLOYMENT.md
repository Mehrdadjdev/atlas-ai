# Private demo deployment

The single-origin site serves the built React app and public synthetic benchmarks, with FastAPI mounted at `/api`. It refuses to start without protected mode and a readable grants file. This is a private demo for trusted users. The local model, PostgreSQL and API remain on loopback. Keep the public reports free of customer data.

## Rehearse locally

Use a migrated database and cached models as described in the [README](../README.md). Generate access keys once using the [access guide](ACCESS.md). Build the frontend and launch the protected site.

```sh
npm --prefix frontend ci
npm --prefix frontend run build
ATLAS_MODE=protected ATLAS_ACCESS_FILE=.atlas/access.json HF_HUB_OFFLINE=1 \
  uv run --locked --extra embeddings uvicorn app.site:create_site --factory --host 127.0.0.1 --port 8080 --no-access-log
```

Open http://127.0.0.1:8080/ and enter a reader key. Confirm the editor key can index a synthetic document and the reader key cannot. Check a citation, a blocked file request, the Evaluation tab and Lock. The public health endpoint is `/api/health`.

## Build an archive

From a clean checkout after `npm --prefix frontend ci`, run `bash deploy/package.sh`. The archive contains the committed runtime, migrations, deployment files, documentation, lockfile and freshly built UI. Credentials, development environments and tracking databases stay outside the package. Verify the printed SHA-256 digest after transfer.

## Optional AWS host

[private-host.yaml](../deploy/private-host.yaml) defines one EC2 instance, encrypted root disk, a security group without ingress and an instance profile for Systems Manager. The template creates infrastructure only. It has been linted locally. A live cloud deployment has not been verified.

Before provisioning, confirm the personal AWS account, region, compute, disk, egress and network charges. Set a budget alarm and an explicit cleanup time. Use an existing VPC and private subnet with outbound connectivity for package downloads and Systems Manager. Choose a trusted Ubuntu 24.04 x86_64 AMI with SSM Agent and the root device named in the template. The host size is a starting point for CPU inference. Performance is unmeasured.

```sh
uvx --from cfn-lint==1.64.0 cfn-lint deploy/private-host.yaml
```

After cost approval, review a CloudFormation change set with parameters Network, Subnet, Image and InstanceType. Review IAM resources before executing it. Record the InstanceId output. Connect using [AWS Systems Manager Session Manager](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-sessions-start.html). Use an approved private transfer method for the archive. Keep keys out of user data, artifacts, session logs and command history.

1. Install Docker with Compose, uv, Python 3.12 and Ollama. Create an unprivileged user named atlas with home /home/atlas. Extract into /opt/atlas. Use the same path for subsequent setup.
2. As an administrator create a private .env file with a random POSTGRES_PASSWORD. Restrict its permissions to the service account. Start the database with `docker compose up -d --wait postgres`. Ensure PostgreSQL and Ollama start after a host restart. Never expose their ports externally.
3. As atlas run `uv sync --locked --extra embeddings --no-dev`, then `.venv/bin/alembic upgrade head`, `.venv/bin/python -m app.embeddings`, `.venv/bin/python -m app.reranker` and `ollama pull qwen3:4b`. Keep the model cache accessible at runtime.
4. Generate the grants file privately off-host and transfer only the digests and roles to /opt/atlas/.atlas/access.json. Use atlas_ai for the default workspace. Protect the file and ensure atlas can read it.
5. Install [atlas.service](../deploy/atlas.service) under /etc/systemd/system, reload systemd and enable the unit. Check `curl -fsS http://127.0.0.1:8080/api/health` on the host. Run the same browser checks as the local rehearsal through a private tunnel.

```sh
aws ssm start-session --target "$INSTANCE_ID" \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["8080"],"localPortNumber":["8080"]}'
```

Keep sensitive data out of this demo. The single host has no redundancy. The Compose database initializes a privileged role suitable for local development. Use a separate least-privilege application role and a dedicated migration role before handling real data. Make and verify backups before updating the database. For rollback, restore the previous verified package with a compatible schema or restore the matching backup. Delete the demo stack once finished and verify resource cleanup. The disposable root volume includes the database and is deleted with the instance.
