# Inkling test driven acceptance plan

Status: proposed tests, not executed tests. This planning pass adds no test code. Write the cases alongside each approved implementation increment; a scenario is complete only when its expected behavior is demonstrated.

## Test driven workflow

1. Select one PRD requirement and write its failing behavior test with deterministic fixtures.
2. Implement the smallest complete behavior across its real boundaries.
3. Make the test pass, then refactor while preserving assertions.
4. Add integration evidence where mocks cannot establish AWS behavior, especially IAM, Cognito, transactions, Streams, SQS delivery, CloudFront caching, and ALB routing.

Use pytest for Python behavior/integration tests and Playwright for browser journeys. A production JWT library must be exercised with signed fixtures and rotating JWKS; do not replace token verification with a permanent test-only bypass. Use botocore stubs or injected adapters for unit tests; use a disposable AWS stack for service-specific evidence. Emulators are useful for feedback but do not prove IAM or managed-service behavior.

## Fixtures and evidence

Fixtures include two distinct Cognito users A/B, expired/wrong-pool/wrong-client/ID tokens, rotated signing keys, blank/default/Unicode/oversized inputs, each current enum, deterministic safe and blocked model responses, a fake clock, and controllable persistence/queue/model failures. Include partial-success and network-timeout outcomes.

Default automated tests make zero Bedrock calls. The separately selected live-AI suite has an explicit invocation cap and never runs inside a load test. Use isolated names/tags, private test data, cleanup instructions, and a recorded gross cost ceiling for any AWS integration run.

Every integration report records environment, release artifact, timestamp, expected/observed result, and correlation/job ID. Do not include tokens, passwords, or creative content containing real personal data. A cloud screenshot alone does not prove duplicate safety or authorization.

## Authentication and authorization checks

All cases in this section are P0.

| Case | Requirement | Setup and action | Expected result |
|---|---|---|---|
| AUTH-01 | FR-01 | Register a new email, verify its code, and sign in | Verification required; correct callback returns to workspace; profile uses verified subject |
| AUTH-02 | FR-01 | Use duplicate email, weak password, invalid code, expired code, and resend flow | Safe, recoverable messages; no application credential row or plaintext password log |
| AUTH-03 | FR-01 | Complete forgotten-password reset, then try old/new password | New credential works and old credential fails through Cognito |
| AUTH-04 | FR-02 | Call every protected route without token and with malformed/expired token | 401; no database mutation or model call |
| AUTH-05 | FR-02 | Use wrong issuer/client, altered signature, unsupported algorithm, ID token, missing scope | Invalid credentials fail; missing scope returns 403 |
| AUTH-06 | FR-02 | Rotate JWKS; present a newly signed valid token | Bounded key refresh accepts it; unknown unverifiable keys fail closed |
| AUTH-07 | FR-02, FR-07, FR-08 | User B requests/deletes A's job and creation; reuse A's cursor | 404 for resource requests; invalid cursor rejected; no leaked title/text/count |
| AUTH-08 | FR-02 | Submit body owner fields and forged pagination keys | Submitted ownership rejected/ignored by explicit schema; server always uses verified subject |
| AUTH-09 | FR-01, FR-10 | Change OAuth state/nonce, reuse callback code, use wrong PKCE verifier or redirect URI | Login callback fails safely; no tokens accepted or left in URL |
| AUTH-10 | FR-01, FR-10 | Log out during polling/audio, then sign in as B | Polls abort, speech stops, A's data clears; browser sends no stale token |
| AUTH-11 | NFR-06 | Inspect storage/network/logs after sign in and logout | No tokens in localStorage, passwords in app database, client secret in JS, or OAuth code in retained URL |
| AUTH-12 | FR-01 | Replay a previously issued access token after logout in an isolated test | Behavior matches documented maximum 5-minute offline-validation window; no claim of instant server revocation |

## API and creative behavior checks

All cases in this section are P0.

| Case | Requirement | Setup and action | Expected result |
|---|---|---|---|
| API-01 | FR-03 | Submit a blank object | Documented defaults are canonicalized; one queued job created |
| API-02 | FR-03, FR-09 | Cover 7 moods, both formats/lengths, and every advanced enum with mocked model capture | Correct controls reach shared prompt builder; stored metadata matches request |
| API-03 | FR-03 | Send broken JSON, null, arrays, numbers, unknown properties, wrong types, invalid enums | 400 or 422 as specified; no admission writes/model calls |
| API-04 | FR-03, FR-14 | Test 60/61 name chars, 100/101 theme chars, whitespace, multilingual and emoji inputs | Boundary accepted/rejected consistently; no silent truncation or accidental Unicode byte-limit bypass |
| API-05 | FR-14 | Send body at/above 8 KiB and missing/wrong content type | Enforce byte limit before parsing; overlimit 413; unsupported media type handled explicitly |
| API-06 | FR-04 | Submit one valid request with a new key | 202 has jobId/statusUrl/time/correlation ID; request returns before model finishes |
| API-07 | FR-06 | Repeat same key and equivalent canonical payload; repeat after simulated response loss | Same job; one quota charge and one outbox logical record |
| API-08 | FR-06 | Reuse key with changed payload, then use same key for another user | First returns 409; second user's independent key scope works |
| API-09 | FR-09 | Return missing title separator, empty text, multiple content blocks, malformed response, and token-limit stop | Documented safe fallback only where usable; invalid/truncated/blocked output is not labeled complete |
| API-10 | FR-12 | Inject model access denial, timeout, SDK exception, database outage | Stable error/status; no raw AWS/account/stack details in browser |
| API-11 | FR-14 | Render script tags and HTML event handlers in title/text/history/errors | Visible text only; no script execution |
| API-12 | FR-08 | Delete a completed creation twice, then deliver its old queue message | Idempotent deletion; terminal tombstone remains; no result recreation |

## Queue and persistence checks

All cases in this section are P0. These are release blockers because a happy-path demo cannot establish durable asynchronous behavior.

| Case | Requirement | Fault or action | Expected result |
|---|---|---|---|
| JOB-01 | FR-05 | Reject one condition in the admission transaction | No orphan job, idempotency row, outbox, or quota increment |
| JOB-02 | FR-05 | Stop publisher/SQS sends after API admits a job | 202 job remains durable; after recovery it dispatches without a second user submission |
| JOB-03 | FR-05, FR-06 | Let SendMessage succeed, then fail publisher's SENT update | Duplicate message possible; one saved creation and one terminal counter release |
| JOB-04 | FR-05 | Lose/expire publisher stream progress while PENDING outbox remains | Scheduled indexed repair dispatches the job; no full-table scan required |
| JOB-05 | FR-06 | Deliver the same job simultaneously to two workers | Only one live lease/model call; losing claimant cannot overwrite status |
| JOB-06 | FR-06 | Crash after lease acquisition or after model returns before persistence | Expired lease repaired; attempts bounded; one creation; possible repeated model cost documented |
| JOB-07 | FR-06 | Resume an old worker after a new lease/version exists | Old worker's completion transaction fails; current version remains authoritative |
| JOB-08 | FR-05, NFR-05 | Fail creation persistence or simulate unknown completion outcome | Completion/result/counter change atomic; retry reconciles from durable state |
| JOB-09 | FR-05, FR-12 | Model throttles temporarily, then recovers | Retryable state and SQS failure response; same job eventually completes within limits |
| JOB-10 | FR-12, FR-14 | Permanent configuration failure or guardrail intervention | Safe FAILED status; no unsafe creation; active count released once; no repeated permanent-error model loop |
| JOB-11 | FR-05, FR-15 | Exceed queue receive limit with an unprocessable message | DLQ receives it and alarm fires; associated active job reaches visible terminal failure by deadline |
| JOB-12 | NFR-03 | Fake clock beyond lease expiry/deadline; delay one GSI update | Repeated reconciliation converges; job terminal within stated deadline tolerance; counter never negative |
| JOB-13 | FR-06 | Return a mixed successful/failed batch to the worker adapter | Correct failed message IDs only; deployed event-source failure setting matches response contract |
| JOB-14 | NFR-05 | Complete jobs in reverse time order, then request multiple history pages | Correct owner/order, stable bounded cursors, no duplicate/missing boundary entries in unchanged dataset |
| JOB-15 | FR-06, FR-11 | Keep expired TTL records physically present and cross UTC midnight | Logical expiry/reset works by explicit time; TTL is not relied on for correctness |
| JOB-16 | FR-08 | Redrive a DLQ message for completed/failed/deleted job | No model invocation or resurrection; operator sees no-op reason |

## Quota and cost checks

All cases in this section are P0.

| Case | Requirement | Action | Expected result |
|---|---|---|---|
| COST-01 | FR-11 | Race 25 new requests for one user against the daily and active limits | Admissions respect both limits exactly; rejected requests create no partial state |
| COST-02 | FR-11 | Race multiple users through both EC2 targets at environment limit 100 | Combined admitted count never exceeds 100; no per-instance-only quota loophole |
| COST-03 | FR-06, FR-11 | Repeat failed transport and duplicate deliveries | No additional user admission charge; at most three model attempts per logical job |
| COST-04 | FR-15, NFR-07 | Pause admission using runtime setting | New jobs reject within 30 seconds; reads continue; existing work follows separate worker pause setting |
| COST-05 | NFR-07 | Load the queue with mocked jobs | Active generation concurrency stays at 2; API autoscaling does not increase Bedrock consumer cap |
| COST-06 | NFR-07 | Inspect budget, tags, resource list, and teardown preview | Known paid baseline, alert destination, expected retained resources, and no mistaken hard budget-cap claim |

## Browser and accessibility checks

All cases in this section are P0.

| Case | Requirement | Action | Expected result |
|---|---|---|---|
| UI-01 | FR-04, FR-10 | Follow QUEUED to PROCESSING to COMPLETED; refresh in each state | Recover same job/result; no automatic resubmit |
| UI-02 | FR-10, FR-12 | Go offline, hide tab, expire token, then reconnect/sign in | Polls back off/pause; form retained; authorized recovery resumes |
| UI-03 | FR-09 | Copy, listen, regenerate, change controls during pending work | Copied/spoken result equals saved content; metadata from submitted inputs; regenerate uses new key |
| UI-04 | FR-12 | Poll for 120 seconds without terminal status | Explain background processing and history recovery; no infinite active spinner |
| UI-05 | FR-13 | Navigate with keyboard/screen reader; use 360px view and reduced motion | Operable controls, visible focus, announced status, no horizontal overflow, immediate readable output |
| UI-06 | FR-09, FR-13 | Deny clipboard permission, remove speech support, choose very long output | Recoverable copy alternative; listen hidden/disabled appropriately; animation never blocks reading/actions |
| UI-07 | FR-07, FR-08 | Open private history, paginate, read and confirm delete | Correct records, appropriate empty states, immediate disappearance after delete |

## Infrastructure and recovery checks

All cases in this section are P0 unless explicitly described as persistent-environment hardening.

| Case | Requirement | Action | Expected result |
|---|---|---|---|
| INFRA-01 | NFR-06 | Access S3, internal ALB, and EC2 directly from the internet | Private assets/origins inaccessible; only CloudFront public entry works |
| INFRA-02 | FR-02, NFR-06 | Read same API URLs as A and B through CloudFront, including errors/query cursors | Authorization/header/query forwarding works; private responses never served from edge cache |
| INFRA-03 | NFR-04 | Send enough requests to observe both targets, then terminate one | Both targets handle traffic before failure; unhealthy node drains; ASG replaces it; safe retries recover interrupted requests |
| INFRA-04 | NFR-01 | Run 5 API requests/sec for 60 seconds with synthetic jobs and mocked generation | Record p95 admission under 2 seconds; no AI calls. Use disposable raised test quotas and reset production caps afterward |
| INFRA-05 | NFR-02 | Separately run at least 20 bounded live short-generation samples | Record actual p50/p95/end-to-end queue time and cost; report whether 60-second target passes |
| INFRA-06 | FR-15 | Inject queue delay, worker error, failed dispatch, zero healthy hosts | Dashboard identifies fault; confirmed SNS subscription receives test alert |
| INFRA-07 | FR-14, NFR-06 | Search test logs, assets, artifacts, and instance metadata policy | No sensitive fixtures or static keys; IMDSv2 enforced; least-privilege negative probes denied |
| INFRA-08 | FR-16 | Deploy one artifact, update, then roll back application release | Known versions and healthy targets; existing saved history still available |
| INFRA-09 | NFR-08 | Restore disposable PITR dataset and repoint a test service | Isolated records verified; counters/outbox reconciled; no unintended model replay; measured RPO/RTO recorded |
| INFRA-10 | FR-16 | Deploy stack from clean parameters and remove disposable environment | Reproducible resources and outputs; explicit retained data list; no orphan ALB/NAT/EIP/volumes/queues |
| INFRA-11 | NFR-04 | Simulate egress-AZ failure | Nightly one-NAT limitation recorded; persistent environment passes only with tested independent egress |

## Later feature checks

| Feature | Required cases before enabling |
|---|---|
| Polly audio, FR-17 | Authorization, async retry/duplicate safety, private S3 object, signed URL expiry, deleted creation invalidation/cleanup, bounded synthesis cost |
| Public sharing, FR-18 | Explicit opt-in, private default, ownership on publish/unpublish, cache invalidation/revocation, no private metadata leakage |
| Account deletion, FR-19 | Reauthentication, queued/running-job fencing, Cognito and content removal, tombstone handling, backup-retention explanation |
| Export, FR-20 | Exact title/text, correct Unicode/line breaks, safe filename and content type, no cross-user download |

## Release gate

All P0 cases need recorded passing evidence. Failed latency/recovery targets remain visible failures or require an explicitly revised requirement; do not label them passed because the happy path worked. Use the codebase assessment's findings to guide regression cases. A build that only hosts the current mock generator on EC2 does not pass.
