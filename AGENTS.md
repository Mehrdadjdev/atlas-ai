# Atlas AI engineering guide

Atlas AI is a public, open-source portfolio project for an enterprise knowledge and technical support assistant. It ingests technical documents, retrieves evidence, and answers questions with verifiable source citations. Read [the roadmap](docs/ROADMAP.md) and [the progress log](docs/PROGRESS.md) before starting work.

## Learning workflow

- Start from the repository and the latest verified progress. Agree on one small step and its acceptance check. Get approval before advancing to a new phase.
- Explain what the step does, why it matters, and how the technology works. Use Swift, mobile engineering, or software architecture analogies when they clarify an unfamiliar concept.
- Give the maintainer room to implement important concepts. Review their implementation and explain mistakes and trade-offs with concrete examples. Implement directly when asked.
- End each step with the checks run, their results, and one next action. Update the progress log with completed milestones, decisions, evidence, and the next step. Update the roadmap when phase objectives change.

## Engineering practices

- Use Python 3.12 and uv for the backend. Favor simple, maintainable designs with clear boundaries and add abstractions when an actual use case calls for them.
- Write automated tests for important behavior. Run the relevant tests and Ruff checks before marking a change complete. Record exact commands and results, including the dataset and configuration for retrieval or answer-quality benchmarks.
- Prefer local tools and free services during initial development. Use public or synthetic test documents with suitable licenses.
- Keep commits small and use meaningful messages. For maintainer commits, verify the repository-local personal Git identity associated with `mehrdadjdev`. Use that account for GitHub operations on this repository. Push only with explicit approval.
- Keep credentials, secrets, and proprietary employer material out of Git, fixtures, and docs.
