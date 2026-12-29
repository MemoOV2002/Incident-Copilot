# Incident Copilot

> AI on-call assistant for observability data. Ask "Why did checkout latency spike at 2pm?" and an agent queries trace/log and deployment data in Postgres, checks service metrics in Prometheus, retrieves runbooks and postmortems via RAG, uses a fine-tuned transformer to classify log lines, then answers with cited evidence.
> It ships through a self-built CI/CD pipeline (Buildkite → GHCR → Kubernetes), whose deploy and pod-health events become data the agent can reason over.

> **Status:** Phases 1 and 2 of 7 are done; Phase 3 (Kubernetes, deploy monitor and metrics) is next. A command-line agent answers incident questions by writing its own SQL, and scored [9 out of 10](#the-agent) on questions I first solved by hand. The mini microservice app runs in Docker Compose with OpenTelemetry traces and logs flowing into Postgres, a load generator keeps traffic steady, failures can be injected on demand, every PR runs unit tests and lint in GitHub Actions, and Buildkite publishes images to GHCR from `main`. The Kubernetes, metrics, RAG and ML parts below are still the plan. See [What works today](#what-works-today) and [Progress](#progress).

## What works today

```
 frontend (TypeScript, :8000) ──► cart (:8003)
          │
          └──────────────────► checkout (:8002) ──► cart (:8003)
                                         └────────► payment (:8001)

 all 4 services ── OTLP ──► OTel Collector
                               ├─ traces ──► Jaeger (UI :16686)
                               ├─ traces ──► ingest ──► Postgres telemetry.spans
                               └─ logs   ──► ingest ──► Postgres telemetry.logs

 migrate (one-shot job) ──► applies db/migrations/*.sql before ingest starts
 loadgen (fake shoppers) ──► frontend
```

| Service | Tech | What it does |
|---|---|---|
| `frontend` | Node, Fastify, TypeScript | Product catalog and prices; calls cart and checkout |
| `checkout` | Python, FastAPI, httpx | Gets the cart total, charges payment, clears the cart |
| `cart` | Python, FastAPI | In-memory carts (lost on restart, on purpose: a future incident scenario) |
| `payment` | Python, FastAPI | Charges cards; declines about 5% at random and logs it; `/chaos` injects latency or errors |
| `otel-collector` | OpenTelemetry Collector | Receives OTLP; sends traces to Jaeger and ingest, logs to ingest |
| `jaeger` | Jaeger | Trace viewer for humans |
| `ingest` | Python, FastAPI, psycopg 3 | Converts OTLP protobuf to rows and bulk-inserts them into Postgres |
| `migrate` | Python, psycopg 3 | Applies pending SQL migrations in order, tracked in `schema_migrations` |
| `postgres` | Postgres 16 + pgvector | The single datastore |
| `loadgen` | Python, httpx | Fake shoppers: browse, add 1 to 3 items, check out about 60% of the time |

- **Zero-code instrumentation:** Python services run under `opentelemetry-instrument`; the Node frontend uses `@opentelemetry/auto-instrumentations-node`, and Fastify's built-in pino logger sends logs with trace and span ids. One request produces one trace across all four services.
- **Logs join traces:** `telemetry.logs` rows carry `trace_id` and `span_id`, so a payment decline log can be joined to its `POST /charge` span.
- **Every service** has `GET /health` (returns its version); most also have `POST /crash` for failure drills.
- **Injectable incidents:** `POST /chaos` on payment sets an error rate or extra latency. The change is printed, not logged, so it never reaches Postgres and the copilot will have to work out the cause from symptoms.
- **CI:** a GitHub Actions workflow runs the ingest unit tests (pytest) and lint (ruff) on every pull request and on pushes to `main`.
- **Image builds:** Buildkite, with a self-hosted agent, runs the ingest tests and builds all seven images on every push. On `main` it also pushes them to GHCR, tagged with the commit SHA. Pull requests from forks are never built on the self-hosted agent.

### Run it locally

Needs Docker Desktop (the whole stack fits on an 8GB laptop).

```bash
docker compose up --build -d

# send a request through the app
curl localhost:8000/api/products

# see the trace in Jaeger: http://localhost:16686

# see the same data in Postgres
docker compose exec postgres psql -U copilot -d copilot \
  -c "select service_name, name, duration_ms from telemetry.spans order by start_time desc limit 10;"

# fake shoppers run automatically (loadgen); change the pace with
LOADGEN_RATE=3 docker compose up -d loadgen

# inject an incident: failing or slow payments, then clear it
curl -X POST localhost:8001/chaos -H 'content-type: application/json' -d '{"error_rate": 0.5}'
curl -X POST localhost:8001/chaos -H 'content-type: application/json' -d '{"latency_ms": 4000}'
curl -X DELETE localhost:8001/chaos

docker compose down
```

## The agent

`agent/agent.py` answers a question by writing SQL, reading the result and trying again until it can answer. The loop is written by hand, with no agent framework.

```bash
# start the app first (see above), so Postgres has data
pip install -r agent/requirements.txt

# free local model through Ollama (the default)
ollama pull qwen3:4b-instruct
python agent/agent.py "How many requests has payment handled?"

# or Claude, with an API key set in AGENT_API_KEY
export AGENT_BASE_URL=https://api.anthropic.com
export AGENT_MODEL=claude-haiku-5-5
export AGENT_MAX_TOKENS=8000
python agent/agent.py "How many requests has payment handled?"
```

- **Safe SQL:** it connects as `agent_reader`, a role that can only read the spans and logs tables. Queries stop after 5 seconds and return at most 50 rows.
- **Recovery:** SQL errors go back to the model as text so it can fix them. It gets a hint when a query finds nothing, can't repeat the same query, and is pushed to try again if it answers right after a failed one.
- **Limits and logs:** it stops after 8 steps. Every model call, query and answer is written to `agent.log` as JSON lines.

### Exam results

`agent/exam.py` asks 10 questions about two injected incidents and checks the answers against [SQL I wrote by hand](db/questions/README.md).

| Model | Setup | Score |
|---|---|---|
| qwen3 4B, local | Short prompt | 0/10 |
| qwen3 4B, local | Prompt that explains the data | 4/10 |
| qwen3 4B, local | Plus the recovery steps above | 4/10 |
| Claude Haiku 5.5 | Same agent | 9/10 |

- **The prompt helped, then the model was the limit.** Explaining the tables took the local model from 0 to 4. After that it kept mistyping dates and joining spans incorrectly, and recovery steps didn't raise the score.
- **The exam had a bug too.** Haiku first scored 10/10, but one pass was a wrong answer that a loose check accepted: it had counted declined cards as successful checkouts. I tightened the check and told the agent what a declined card looks like, and the full rerun scored 9/10. The question it missed could be read two ways. I reworded it, and it now passes when run on its own.
- **What the score doesn't show:** it checks the facts in an answer, not the explanation. The same questions were also used to improve the prompt, so Phase 6 will add new ones. The incident data is not in this repo, so the exam only runs against my local database for now.

## Progress

**Phase 1 (data and database)**

- [x] Payment, checkout, cart and TypeScript frontend services, each with its own Dockerfile
- [x] Docker Compose stack with Postgres
- [x] Zero-code OpenTelemetry tracing across all 4 services, viewed in Jaeger
- [x] `telemetry.spans` table, ingest service, and Collector fan-out to Jaeger and Postgres
- [x] Migrations as a one-shot Compose job
- [x] `telemetry.logs` table with logs from the Python services and the Node frontend
- [x] Unit tests for ingest, run by GitHub Actions on every PR
- [x] Lint (ruff) in GitHub Actions
- [x] Load generator and injectable latency/errors (chaos) for incident scenarios
- [x] [10 hard SQL questions](db/questions/README.md) answered by hand, with `EXPLAIN ANALYZE` notes
- [x] Buildkite pipeline on a self-hosted agent: tests, image builds, and pushes to GHCR from `main`

**Phase 2 (agent)**

- [x] Read-only database role for the agent
- [x] Text-to-SQL tool with a timeout and row limit
- [x] Hand-written agent loop with a step cap
- [x] Structured logging of every step
- [x] 10-question exam: 9/10 with Claude Haiku 5.5 (goal: 7)

Phases 3 to 7 are in the [Roadmap](#roadmap).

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
| Mini app | Generates realistic telemetry | 4 services: TypeScript frontend (Fastify) plus Python FastAPI checkout, cart and payment; zero-code OTel; a load generator and injectable latency and errors in payment; `GET /health` (returns version) and `POST /crash` |
| Ingestion | Telemetry → Postgres | OTel Collector fans out to Jaeger and a custom Python ingest service, which writes the spans and logs tables |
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
| GitHub Actions | Fast PR checks | `.github/workflows/tests.yml`: unit tests (pytest) and lint (ruff) on every PR; hosted runners |
| Terraform (later) | Infrastructure as code | Manages the kind cluster setup and the Fly/Render demo, so infra changes are reviewable and can be rolled back |

## Tech stack
- **Language:** Python (services, ingest, agent, ML, monitor); TypeScript for the frontend service and UI
- **DB:** Postgres 16 + pgvector (only database; no MySQL)
- **Observability:** OpenTelemetry (zero-code, Python and Node) + Collector (traces, logs); Jaeger for viewing traces; Prometheus + Grafana (metrics, dashboards)
- **ML:** PyTorch (MPS backend), Hugging Face `transformers` / `datasets`
- **Embeddings:** small local sentence-transformer (e.g. `all-MiniLM-L6-v2`)
- **Agent LLM:** Claude Haiku 5.5, or a free local qwen3 4B through Ollama; switched with environment variables
- **Containers:** Docker; Docker Compose for quick local dev
- **CI/CD:** GitHub Actions for PR checks; Buildkite (self-hosted agent) for builds and deploys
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
- **Models:** small only. Fine-tuning a MiniLM/DistilBERT-size encoder on MPS is fine; nothing larger than about 4B locally.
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

## Repo layout
Built so far:
```
incident-copilot/
├── apps/{frontend,checkout,cart,payment}/   # services + Dockerfiles
├── apps/loadgen/                            # fake shoppers (steady traffic)
├── collector/config.yaml                    # OTel Collector pipelines
├── db/migrate.py, db/migrations/            # migration runner, 001 spans, 002 logs, 003 error index,
│                                            #   004 read-only agent role
├── db/questions/                            # 10 SQL questions with answers and index notes
├── agent/agent.py, agent/sql_tool.py        # agent loop and read-only SQL tool
├── agent/exam.py, agent/exam.json           # 10-question exam
├── agent/Modelfile                          # settings for the local model
├── ingest/                                  # OTLP → Postgres service + unit tests
├── .buildkite/pipeline.yml                  # test → build → push (push only on main)
├── .buildkite/{build,push}-images.sh        # build and publish all 7 images
├── .github/workflows/tests.yml              # pytest + ruff on every PR
├── docker-compose.yml
└── README.md
```

Planned:
```
incident-copilot/
├── apps/                 # mini microservices (OTel-instrumented, /health + /crash)
├── ingest/               # OTLP → Postgres ingest service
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
│   └── tests.yml         # lint + unit tests on PRs
├── docker-compose.yml
└── README.md
```

## Design decisions
- Replaced the OpenTelemetry demo app with a self-built mini app because of the 8GB RAM limit (bonus: hands-on OTel instrumentation).
- Hand-written agent harness (no LangChain/LlamaIndex) to keep the tool loop transparent.
- Postgres + pgvector as the single datastore instead of a separate vector DB.
- Collector fan-out: Jaeger for humans, a custom ingest service into Postgres for the agent.
- Frontend in TypeScript, backend services in Python, to show OTel working across two languages.
- Migrations run as a one-shot Compose job, so ingest never starts against a missing table.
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
- Zero-code OTel across Python and Node: one trace across 4 services, logs linked to spans
- OTLP protobuf ingest into Postgres: schema and index choices for spans and logs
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
