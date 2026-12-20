# Atlas AI roadmap

Build an enterprise knowledge and technical support assistant that ingests technical documents, retrieves relevant evidence, and generates grounded answers with accurate citations. Build and verify each phase in small steps using local tooling and free services during initial development.

| Phase | Objective | Planned work |
| --- | --- | --- |
| 1. Backend foundation | Establish a reproducible backend with automated checks | Python 3.12, uv, FastAPI, Pydantic, PostgreSQL, pgvector, SQLAlchemy, Alembic, Docker and Docker Compose, Pytest, Ruff, and GitHub Actions |
| 2. Document ingestion | Turn source files into searchable, traceable chunks | Ingest PDF, Markdown, and plain text. Extract and chunk text, preserve source locations, generate embeddings with Sentence Transformers and Hugging Face, and store vectors in pgvector. |
| 3. Retrieval and grounded answers | Retrieve evidence and answer questions with citations | Implement semantic and keyword search, combine them in hybrid retrieval, rerank results, and integrate configurable LLM providers starting with local Ollama. Cite the source evidence and support abstention when evidence is insufficient. |
| 4. Automated evaluation | Measure retrieval, answer quality, and latency reproducibly | Track Recall@K, Precision@K, MRR, faithfulness, citation accuracy, abstention accuracy, and latency on a versioned evaluation dataset. Record baseline results and track experiments with MLflow later. |
| 5. Frontend | Make the assistant and its evidence accessible through a web app | Build a React and TypeScript interface for document management, conversation history, cited answers, and an evaluation dashboard. |
| 6. Agents and deployment | Extend the assistant with controlled tool use and deploy it | Implement LangGraph workflows, MCP integration, tool calling, security controls, and AWS deployment. |
| 7. Realistic documents | Close the gaps the stress evaluation found on realistic documents | Accept documents of any practical size, tolerate line wraps in quoted evidence, carry section headings with passages, abstain when a code, version or qualifier does not match, and make keyword search contribute to hybrid retrieval. Tune on the v7 stress set and validate once on the sealed v8 set. |
| 8. Evidence reliability | Stop losing correct answers when the evidence model miscopies a quote | Count rejected quotes, measure run-to-run variation, then test hiding section labels, other local models and selecting evidence by line number in place of copied text. Tune on v1 to v8 and validate once on the sealed v9 set. |

## Release status

The local demo includes all six phases through protected workspaces, the support workflow, aggregate MLflow tracking and release packaging. [Private deployment](DEPLOYMENT.md) includes an EC2 template and host setup. The [cost review](DEPLOYMENT.md#cost-review) is complete. Cloud provisioning is deferred while the project stays on free tooling, so the local demo is the supported release. CI installs the release archive on Linux and checks the protected site, both directly and under the hardened systemd unit. A Linux runner answered a question through the unit with local models and reproduced the frozen v6 workflow on CPU. Phase 6 is complete except for a live cloud host, which stays deferred. Phase 7 is complete: Atlas stores documents of realistic size, carries section headings with passages and checks error codes and versions before it answers. The stress set rose from 39/58 to 48/58 while an unseen holdout stayed at 31/42 with better citations and refusals, so the remaining weaknesses are documented and open. Phase 8 is in progress and targets the first of them: correct answers lost when the evidence model miscopies a quote. Local test results describe synthetic benchmarks.

See [the progress log](PROGRESS.md) for verified milestones and the current next step.
