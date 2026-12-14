# Incident Copilot

> AI on-call assistant for observability data. Ask "Why did checkout latency spike at 2pm?" and an agent queries trace/log and deployment data in Postgres, checks service metrics in Prometheus, retrieves runbooks and postmortems via RAG, uses a fine-tuned transformer to classify log lines, then answers with cited evidence.
> It ships through a self-built CI/CD pipeline (Buildkite → GHCR → Kubernetes), whose deploy and pod-health events become data the agent can reason over.

> **Status:** planning. Nothing is built yet; this README is the project plan and will be updated as each phase lands.

## Goals
1. **Agentic work:** build the agent harness (tool loop) from scratch, not with LangChain/LlamaIndex.
2. **RAG:** chunking, embeddings, hybrid search, reranking, citations.
3. **Databases:** Postgres schema design, indexing, query plans, pgvector.
4. **Transformers:** fine-tune a small encoder and compare it against an LLM baseline.
5. **End-to-end:** data → backend → agent → UI → evals → CI → deploy.
6. **CI/CD and deployment:** Docker, Buildkite with a self-hosted agent, GitHub Actions for PR checks, image registry, Kubernetes (rolling updates, probes, restarts).
7. **Ops stack:** metrics and dashboards (Prometheus + Grafana); later, infrastructure as code (Terraform) and a small optional AWS piece.

## Architecture

```
 Mini microservice app (OTel-instrumented)      Runbooks + postmortems (markdown)
     │ traces, logs      │ /metrics                          │ chunks + embeddings
     │                   ▼                                   │
     │      Prometheus ──► Grafana (dashboards)              │
     │                                                       │
     └──────────────► Postgres + pgvector ◄──────────────────┘
                                 ▲            │
     Deploy monitor ─────────────┘            │
     (deploys, pod health, restarts)          │
   Chat UI + API (FastAPI) ──► Agent harness ◄── Eval suite (golden Q&A, CI)
                                      │
       ┌──────────────────┬───────────┴───────┬──────────────────┐
 Text-to-SQL tool    Metrics tool       Hybrid RAG search    Log classifier
 (read-only role)    (PromQL query)     (BM25 + pgvector)    (fine-tuned encoder)
```

### Delivery pipeline

```
 git push ──► Buildkite (self-hosted agent) ──► GHCR ──► kind cluster (local K8s) ──► Deploy monitor ──► Postgres
              tests + evals (local Ollama)     images     kubectl set image              deployments,
              docker build, tag = commit SHA              rolling update                 health_checks
```

- Every PR also runs a small **GitHub Actions** workflow (lint + unit tests) on GitHub's hosted runners, so basic checks work even when the self-hosted agent is offline. Buildkite stays in charge of evals, image builds and deploys.
- Public demo runs on Fly.io or Render free tier (kind is local only and not reachable from the internet).

### Components
| Component | Responsibility | Key details |
|---|---|---|
| Mini app | Generates realistic telemetry | 3–4 FastAPI services (e.g. frontend, checkout, cart, payment), OTel Python SDK, injectable latency and errors, load generator, `GET /health` (returns version) and `POST /crash` on each service |
| Ingestion | Telemetry → Postgres | OTel Collector or a custom exporter; spans + logs tables |
| Postgres + pgvector | Single datastore | Spans, logs, deployments, health checks, doc chunks, embeddings; time-based partitioning; read-only DB role for the agent |
| Agent harness | Plan → call tools → observe → answer | Custom loop, JSON tool schemas, retries, max-step cap, traces its own steps with OTel |
| Metrics tool | Answers "when did latency/errors spike?" | Read-only PromQL queries against the Prometheus HTTP API (error rate, p95 latency, CPU/memory); time range and step capped |
| Text-to-SQL tool | Answers data questions | Schema-aware prompt, read-only, query timeout, row limit; can join telemetry with deploy events ("spike started right after deploy abc123") |
| Hybrid RAG | Retrieves runbooks/postmortems | BM25 (Postgres full-text) + vector search, reranker, chunk-level citations |
| Log classifier | Labels log lines (error, timeout, auth, db, etc.) | Fine-tuned DistilBERT/MiniLM; F1 reported vs. a zero-shot LLM baseline |
| Eval suite | Measures quality | 30–50 golden questions; tracks answer accuracy, retrieval hit rate, tool-call count, latency |
| UI + API | User-facing | FastAPI backend, simple React (or HTMX) chat UI showing tool calls and citations |
| Buildkite pipeline | CI/CD | `.buildkite/pipeline.yml`: test → eval → build → push → deploy; self-hosted agent keeps secrets and Ollama local |
| Image registry | Stores built images | GitHub Container Registry (GHCR), tagged with the git commit SHA; rollback = redeploy an older tag |
| Kubernetes (kind) | Runs the services | Single-node local cluster; Deployments with liveness/readiness probes; rolling updates |
| Deploy monitor | Deploy + health events → Postgres | Python, official `kubernetes` client; watches pod status and restart counts, polls `/health`, records each deploy |
| Prometheus + Grafana | Metrics + dashboards | Slim setup in kind: plain Prometheus (no full kube-prometheus-stack), scrapes each service's `/metrics` (`prometheus-client`), 15s interval, 24h retention, memory limits; Grafana with one provisioned dashboard |
| GitHub Actions | Fast PR checks | `.github/workflows/ci.yml`: lint (ruff) + unit tests on every PR, hosted runners |
| Terraform (later) | Infrastructure as code | Manages the kind cluster setup and the Fly/Render demo, so infra changes are reviewable and can be rolled back |

## Tech stack
- **Language:** Python (backend, agent, ML, monitor); TypeScript only for the UI if needed
- **DB:** Postgres 16 + pgvector (only database; no MySQL)
- **Observability:** OpenTelemetry Python SDK + Collector (traces, logs); Prometheus + Grafana (metrics, dashboards)
- **ML:** PyTorch (MPS backend), Hugging Face `transformers` / `datasets`
- **Embeddings:** small local sentence-transformer (e.g. `all-MiniLM-L6-v2`)
- **Agent LLM:** cheap API model, or a 1–3B local model through Ollama for zero cost
- **Containers:** Docker; Docker Compose for quick local dev
- **CI/CD:** Buildkite (self-hosted agent)
- **Registry:** GitHub Container Registry (GHCR)
- **Orchestration:** Kubernetes via `kind` locally, managed with `kubectl`
- **Public hosting:** Fly.io or Render free tier
- **Infrastructure as code (later):** Terraform
- **Cloud (optional, last):** AWS free tier, e.g. one S3 bucket, created with Terraform and torn down after

## Constraints
- **Hardware:** must run on a laptop with 8GB RAM, so the stack uses a small self-built app instead of the OpenTelemetry Astronomy Shop demo (about 6GB for Docker).
- **Kubernetes on 8GB:** one kind node only. Run Postgres and Ollama outside the cluster.
- **Metrics on 8GB:** slim Prometheus + Grafana only (short retention, memory limits, no Alertmanager or full monitoring bundle). Stop them when not needed.
- **CI availability:** Buildkite builds run only while the self-hosted agent is online.
- **Models:** small only. Fine-tuning a MiniLM/DistilBERT-size encoder on MPS is fine; nothing larger than about 3B locally.
- **Budget:** keep spend near zero (free tiers, local models where possible).
- **No frameworks for the core loop:** the harness is hand-written, so every step is visible and explainable.

## Roadmap
1. **Data and database:** Build the mini app with OTel, load spans and logs into Postgres, design schema and indexes. Write 10 hard SQL questions and answer them by hand. Dockerize each service; set up the Buildkite agent with a test step and push images to GHCR. Add a GitHub Actions workflow that runs lint and unit tests on every PR.
   - *Done when:* data flows continuously; 10 queries are documented with `EXPLAIN ANALYZE` notes; a push runs tests and publishes images; PRs show a green Actions check.
2. **Harness:** Command-line agent with one text-to-SQL tool, structured logging, step cap.
   - *Done when:* the agent answers at least 7 of the 10 hand-written questions correctly.
3. **Kubernetes, monitor and metrics:** Deploy the services to kind with probes; add the Buildkite deploy step (`kubectl set image`); build the deploy monitor writing `deployments` and `health_checks` to Postgres. Add `/metrics` to each service, run slim Prometheus + Grafana in kind, and give the agent a metrics tool.
   - *Done when:* a push deploys with a rolling update; hitting `/crash` shows a restart in Postgres; a Grafana dashboard shows error rate and latency per service; the agent can answer "did a deploy cause this?" and "when did latency spike?" questions.
4. **RAG:** Write about 15 fake runbooks/postmortems tied to the injected failures; add hybrid search, reranking, citations.
   - *Done when:* answers cite the correct doc for the incident scenarios.
5. **Transformer:** Label about 2k log lines, fine-tune the encoder, expose it as an agent tool.
   - *Done when:* F1 for fine-tuned vs. LLM baseline is in the README.
6. **Evals:** Golden set of 30–50 questions; metrics run as a Buildkite step on every PR (local Ollama model).
   - *Done when:* the pipeline fails if accuracy drops below the set threshold.
7. **Ship it:** UI, public deployment, README with architecture diagram, demo GIF, and results.
   - *Done when:* public demo URL is live and the README is finished.

**After the demo works (extras):**

8. **Terraform:** Put the kind cluster setup and the Fly/Render demo under Terraform; plan and apply from the terminal, state kept out of git.
   - *Done when:* the demo infrastructure can be destroyed and recreated with `terraform apply`.
9. **AWS (optional):** One tiny free-tier piece created with Terraform, such as an S3 bucket for runbooks or Postgres backups, with a least-privilege IAM user. Tear it down after.
   - *Done when:* `terraform apply` creates it, the app uses it, and `terraform destroy` removes it with no leftover cost.

## Planned repo layout
```
incident-copilot/
├── apps/                 # mini microservices (OTel-instrumented, /health + /crash)
├── ingest/               # collector config / exporters → Postgres
├── db/                   # migrations, schema (incl. deployments, health_checks), seed + SQL notebooks
├── agent/                # harness loop, tool registry, prompts
│   └── tools/            # sql_tool.py, rag_tool.py, classify_tool.py
├── rag/                  # chunking, embedding, hybrid search, rerank
├── ml/                   # labeling, fine-tuning, evaluation of the classifier
├── evals/                # golden set + eval runner
├── api/                  # FastAPI app
├── ui/                   # chat front end
├── monitor/              # deploy + pod-health monitor (kubernetes client)
├── k8s/                  # Deployments, Services, monitor manifests
├── docs/runbooks/        # RAG corpus (markdown)
├── k8s/monitoring/       # slim Prometheus + Grafana manifests, dashboard JSON
├── infra/terraform/      # (later) kind + Fly/Render demo, optional AWS
├── .buildkite/
│   └── pipeline.yml      # test → eval → build → push → deploy
├── .github/workflows/
│   └── ci.yml            # lint + unit tests on PRs
├── docker-compose.yml
└── README.md
```

## Design decisions
- Replaced the OpenTelemetry demo app with a self-built mini app because of the 8GB RAM limit (bonus: hands-on OTel instrumentation).
- Hand-written agent harness (no LangChain/LlamaIndex) to keep the tool loop transparent.
- Postgres + pgvector as the single datastore instead of a separate vector DB.
- Delivery pipeline choices:
  - **Buildkite for builds and deploys, plus a small GitHub Actions workflow:** Actions runs lint and unit tests on PRs (hosted, works when the self-hosted agent is offline). Buildkite: self-hosted agent keeps secrets local and lets evals use a local Ollama model at zero cost.
  - **GHCR instead of Docker Hub:** free, same GitHub login, no pull limits for own images.
  - **kind instead of minikube:** faster start, widely used in CI, one node fits on an 8GB laptop.
  - **Postgres instead of MySQL:** one database saves RAM and keeps everything queryable in one place.
  - **Monitor feeds the agent:** deploy and pod events let the copilot connect incidents to deploys.
  - **Public demo on Fly/Render:** hosted Kubernetes always costs money for nodes.
  - **Prometheus + Grafana for metrics:** metrics are the third signal on-call engineers check, so the agent can answer "when did latency spike?"; kept slim to fit 8GB.
  - **Terraform and AWS come last:** they add scope (and AWS adds cost), so they wait until the demo works. AWS stays a tiny, torn-down free-tier piece.

## Highlights to write up (filled in as built)
- Harness design: tool schemas, failure handling, step limits, self-tracing
- SQL safety: read-only role, timeouts, row limits
- Retrieval quality: hybrid vs. vector-only numbers
- Fine-tuned encoder vs. LLM: F1, latency, cost
- Eval-driven development in CI
- Pipeline: push → tested, built, deployed to Kubernetes with zero downtime; images tagged by commit SHA; rollback by redeploying a tag
- Self-hosted Buildkite agent: why, and the trade-offs
- Deploy-aware incident answers: correlating latency spikes with rollouts and restarts
- Metrics: what the service dashboards show, and how the agent uses PromQL alongside SQL
- PR checks in GitHub Actions vs. deploys in Buildkite: why split them
- (Later) Infrastructure as code: rebuilding the demo from Terraform

## License

MIT
