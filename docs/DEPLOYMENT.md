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

Check the archive before using it. The smoke script extracts it into an empty directory, starts a disposable PostgreSQL project, installs the locked runtime, applies migrations and serves the protected site with the command from the systemd unit. It checks the built UI, the public reports, key and role enforcement, and authenticated reads from the migrated database. It removes its database and files on exit.

```sh
bash deploy/smoke.sh .atlas/atlas-<commit>.tar.gz
```

Set `POSTGRES_PORT` and `ATLAS_SMOKE_PORT` when ports 5432 and 8080 are in use, for example beside a development database. CI builds the archive and runs this script on Ubuntu 24.04 x86_64 for pushes and pull requests to main. With `ATLAS_SMOKE_UNIT=1` the script follows the host layout instead. It creates the atlas user, installs under /opt/atlas, keeps the database password in a private .env file and enables [atlas.service](../deploy/atlas.service) before running the same checks. That mode needs Linux with systemd and sudo, refuses to replace an existing installation and removes everything it created. Use it only on a disposable machine. CI runs both modes. Neither mode downloads models, calls Ollama or indexes a document.

Add `ATLAS_SMOKE_MODEL=1` to either mode once Ollama is serving the configured answer model. The script then caches the embedding and reranking models for the service account, indexes a synthetic document as an editor and asks one question as a reader. It expects an answer that cites the indexed passage within the default 60 second model timeout. The [Linux inference workflow](../.github/workflows/linux-inference.yml) runs this under the systemd unit with a checksum-verified Ollama release, then runs the frozen v6 workflow. It runs on request or when its file changes.

## Optional AWS host

[private-host.yaml](../deploy/private-host.yaml) defines one EC2 instance, encrypted root disk, a security group without ingress and an instance profile for Systems Manager. The template creates infrastructure only. It has been linted locally. The release archive installs on Linux in CI and the hardened systemd unit serves it as the atlas user, including a cited answer from local models. A live cloud deployment has not been verified.

Before provisioning, confirm the personal AWS account, region, compute, disk, egress and network charges. Set a budget alarm and an explicit cleanup time. Use an existing VPC and private subnet with outbound connectivity for package downloads and Systems Manager. Choose a trusted Ubuntu 24.04 x86_64 AMI with SSM Agent and the root device named in the template. The host size is a starting point for CPU inference. Performance is unmeasured.

```sh
uvx --from cfn-lint==1.64.0 cfn-lint deploy/private-host.yaml
```

### Cost review

Reviewed on 2026-12-18. The project prefers local tools and free services, so cloud provisioning is deferred. The local loopback demo remains the supported way to show Atlas. Nothing has been provisioned and nothing here has been measured on AWS.

Prices are on-demand Linux rates in USD before tax, read from the public AWS price files (EC2 published 2026-12-17, VPC published 2026-12-14). Recheck them before provisioning.

| Item | Stockholm | Frankfurt | Milan |
| --- | ---: | ---: | ---: |
| m6i.xlarge, 4 vCPU and 16 GiB, per hour | 0.2040 | 0.2300 | 0.2240 |
| m7i-flex.large, 2 vCPU and 8 GiB, per hour | 0.1017 | 0.1147 | Unavailable |
| gp3 storage per GB-month | 0.0836 | 0.0952 | 0.0924 |
| Public IPv4 address per hour | 0.005 | 0.005 | 0.005 |
| NAT gateway per hour, plus the same rate per GB | 0.046 | 0.052 | Not checked |

Session Manager adds no charge on EC2 and the first 100 GB of monthly data transfer out is free. Local VAT may apply on top. Milan is an opt-in region. Stockholm is enabled by default and was the cheapest region checked.

| Scenario in Stockholm with m6i.xlarge and 64 GB | Monthly cost before tax |
| --- | ---: |
| Local demo | $0 |
| Two four-hour sessions, then delete the stack | About $2 |
| Stopped between demos, storage only | $5.35 plus $0.21 per running hour |
| Always on in a public subnet without ingress | $157.92 |
| Always on in a private subnet behind a NAT gateway with its own address | $191.50 |

Findings to resolve before any provisioning:

- The template expects a private subnet with outbound access. In a new account that means a NAT gateway, which bills hourly even while the instance is stopped. Interface endpoints for Systems Manager cost about $23 per month and provide no route for package, container or model downloads. A public subnet with an auto-assigned address and no ingress rules costs $3.65 per month while running. It gives the host a public address protected only by the security group. This would be a template change.
- The 1.5 second median was measured on Apple Silicon. A four-CPU x86_64 GitHub runner later [measured a 10.2 second median](https://github.com/Mehrdadjdev/atlas-ai/actions/runs/50480312567) with a 10.8 second maximum, well inside the 60 second model timeout. That runner is not an EC2 host and its processor differs from the m6i family. Latency on the planned instance class is still unmeasured.
- New-account credits apply only to people who have never had an AWS account. The free account plan closes when its credits or six months run out. The eligible instance list includes m7i-flex.large and excludes m6i.xlarge. Whether the free plan can launch m6i.xlarge was not confirmed.
- Spot capacity, GPU instances, Graviton and Lightsail were considered and set aside for a short verification. Spot saves cents per session, GPU quota for new accounts is unconfirmed, Graviton needs an arm64 image and lock check, and Lightsail bills a flat $84 per month for 16 GB.
- Still missing for production: verified backups, a least-privilege database role, a budget alarm, root MFA with a separate admin identity, automated host setup, TLS with a domain, rate limiting and monitoring.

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
