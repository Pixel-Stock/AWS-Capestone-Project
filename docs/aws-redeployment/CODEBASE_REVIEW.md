# Inkling codebase assessment

This assessment separates behavior visible in the repository from assumptions about the previous AWS deployment. Line references identify the files as reviewed on 2 December 2026.

## Current application

The browser sends one synchronous request to a Lambda Function URL and waits for the entire generated result. The Python handler calls Bedrock and can optionally save the result to DynamoDB if `TABLE_NAME` is configured. Nothing in the repository establishes whether that table or an S3 bucket existed in the suspended account.

The interface already supports poems and stories, seven moods, short and long output, tone, style, perspective, copying, regeneration, a typewriter reveal, and browser speech synthesis. Preserve these features. Login, private history, queues, load balancing, and reproducible infrastructure need new implementation.

## Files reviewed

| File | Present purpose | Proposed disposition |
|---|---|---|
| `frontend/index.html` | Generator and reading views | Keep layout; add sign in entry, account controls, private history, job status, and accessible announcements |
| `frontend/app.js` | Request, state, animation, copying, speech | Replace endpoint configuration; add Cognito integration, asynchronous jobs, polling, history, and safe errors |
| `frontend/style.css` | Dark literary design and mobile layout | Extend for login/history/status; add reduced motion support and verify contrast |
| `backend/generate_handler.py` | Function URL handler with embedded generation/persistence logic | Extract shared generation logic; replace transport with an SQS worker and transactional completion |
| `local_server.py` | Python static server with real Bedrock calls | Retire duplicated prompt code; use the shared API locally behind an explicit live mode |
| `dev-server.js` | Express server returning canned poems and stories | Keep as explicitly labeled fixture mode or replace with contract fixtures; never use as production API |
| `package.json` | Express dependency and start/dev scripts | Add separate frontend and fixture instructions; lock dependencies and define intentional verification commands |
| `.gitignore` | Ignores node modules, `.env`, and lockfile | Include Python caches, virtual environments, generated artifacts, local secrets; stop ignoring the chosen lockfile |
| `README.md` | Original demo link and mock start instructions | After approval, add new setup/run/deployment paths, ownership, costs, and replacement URL |
| `PRD.md` | Original challenge requirements | Preserve; explicitly supersede challenge-only goals after migration approval |
| `TDD.md` | Earlier synchronous serverless design | Preserve; use new TRD for migration implementation |
| `HANDOFF_PROMPT.md` | Historical instruction to immediately build demo | Preserve; do not use it to initiate this migration |
| `inkling_aws_architecture.png` | Earlier S3/CloudFront, Lambda, Bedrock, optional DynamoDB diagram | Preserve as historical; new diagram is in this review directory |
| `backend/__pycache__/...pyc` | Untracked generated Python cache | Not an application source; leave untouched and ignore in a later implementation change |

## Findings that affect migration

| Priority | Evidence | Why it matters | Required change |
|---|---|---|---|
| High | `frontend/app.js:9` | Production calls an old account's hardcoded Function URL; only hostname `localhost` selects local mode | Deploy public runtime configuration; call same-origin `/api/v1` and support explicit local configuration |
| High | `backend/generate_handler.py:152` | No token validation or user ownership boundary exists in the handler | Authenticate at EC2 API, derive identity from verified Cognito `sub`, authorize every read/write |
| High | `backend/generate_handler.py:116` | DynamoDB records all share `PK=GALLERY`; no private owner key or history endpoint | Use per-user keys and an owner-scoped query; never expose the old gallery as private history |
| High | `backend/generate_handler.py:135` | A failed DynamoDB save is only logged; caller still gets success | Final job status and creation must commit together; surface durable failure rather than claim saved history |
| High | `backend/generate_handler.py:60` and `:175` | Valid JSON can be a list, string, or null, then `.get()` fails; some malformed types are coerced instead of rejected | Strict object/schema validation, byte limits, enum validation, predictable 400/413/422 responses |
| High | `backend/generate_handler.py:180` | Tone/style/perspective enter prompts without server-side allowlists | Enforce the interface's enums; text sanitization alone does not prevent prompt injection |
| High | `backend/generate_handler.py:201` | Each request tries hardcoded region/model pairs despite declared `REGION` and `MODEL_ID`; the reusable client is bypassed | Use one configured and verified model/profile; bounded retries for transient errors; fail clearly on access/configuration errors |
| High | `backend/generate_handler.py:234` | Raw AWS failure details are returned to the browser | Stable public error codes and correlation IDs; keep diagnostic details in restricted logs |
| Medium | `backend/generate_handler.py:184`; `local_server.py:160`; `dev-server.js:191` | Logs include names, themes, or full payloads | Structured metadata logs without prompts, output, credentials, or tokens |
| Medium | `frontend/app.js:132` | Fetch has no timeout/abort, durable job ID, authentication header, or recovery on refresh | Accept a job ID, poll with backoff, resume from history, cancel requests on navigation/logout |
| Medium | `frontend/app.js:149`, `:204`, `:220` | UI remains loading through per-character reveal; a long piece can animate for tens of seconds | Separate backend completion from optional animation; provide immediate reading/reduced motion |
| Medium | `frontend/index.html:41` and `:46`; handler `:175` | UI permits 80/120 characters while backend truncates at 60/100 | Adopt one schema; show validation instead of silently dropping user text |
| Medium | `frontend/app.js:197` | Story display appends promotional text not present in copied or spoken output | Keep generated content consistent; move any helper copy outside the creation body |
| Medium | `local_server.py:74`; handler `:71`; `dev-server.js:182` | Three development/runtime paths disagree; Python local path ignores advanced controls | One shared generation service and versioned API contract; fixtures must implement the same job states |
| Medium | `package.json:6`; `.gitignore:4` | No test/deploy scripts, Python dependency manifest, or committed JavaScript lockfile | Explicit dependencies, lockfiles, and reproducible packaging before CI/deployment |
| Medium | Handler docstring `:9`, default `:29`, root README and TDD | Nova 2 Lite in prose differs from Nova Lite candidates in executing code | Treat code as current behavior; select and verify one actual supported model during preflight |
| Medium | Entire source inventory | No infrastructure template, production HTTP service, health checks, CI, or test suite exists | Add these deliberately; uploading the existing mock server to EC2 would still generate canned responses |

The use of `textContent` for generated content in `frontend/app.js:193` and `:224` is a useful protection against HTML injection. Retain it in results, history titles, and error rendering. Browser speech synthesis already works without Polly; Polly is an optional product extension.

## Proposed implementation map

All paths below are future files or future edits, not code delivered in this planning pass.

| Area | Proposed paths | Responsibilities |
|---|---|---|
| Browser | `frontend/config.js`, `auth.js`, `api.js`, `history.js`, existing UI files | Public configuration, OAuth redirect, access tokens, job client, private history, accessible state |
| EC2 service | `backend/api/main.py`, `auth.py`, `schemas.py`, `repository.py` | FastAPI served with a production ASGI server; JWT verification; input validation; transactional admission; owner-scoped reads |
| Shared generation | `backend/shared/generation.py`, `bedrock_client.py`, `errors.py` | Prompt building, configured Bedrock call, response parsing, timeouts and error classification |
| Background jobs | `backend/workers/generate.py`, `publish_outbox.py`, `reconcile.py` | SQS generation, durable dispatch, leased processing, terminal transitions, stuck-job recovery |
| Dependencies | `backend/requirements.in` plus a resolved lock/constraints file, chosen JS lockfile | Reproducible deployment artifacts with verified compatible versions |
| Infrastructure | `infra/template.yaml`, `infra/parameters.example.json` | CloudFormation/SAM resources, IAM, network, retention, alarms, environments |
| Deployment | `scripts/package.*`, `scripts/deploy.*`, `scripts/teardown.*`, `ops/` | Versioned artifacts, deployment checks, runbooks; destructive teardown requires explicit execution later |
| Verification | `tests/unit/`, `tests/contracts/`, `tests/integration/`, `tests/e2e/` | Cases in the test plan; fixtures default to no AWS calls |

## Historical requirements to replace

The old PRD excludes accounts and personal data, promises a no-login demo, and organizes work over three days. The new request makes authenticated private storage and an evening build the priorities. The old TDD's guaranteed-zero-cost language, fixed free allowances, mandatory model-access request workflow, and model-specific IAM examples must not be copied as current deployment requirements. Actual account plan, model access, service prices, and inference-profile permissions require preflight verification.

This is a static assessment. No statement here confirms live service health, the contents of a former S3 bucket, deployed IAM permissions, or actual model performance.
