# Inkling technical requirements and design

Version 2 proposal, 2 December 2026. Status: manual review. Implements the P0 requirements in [PRD.md](PRD.md); verification scenarios are in [TEST_PLAN.md](TEST_PLAN.md).

## Architecture decisions

The static interface belongs in private S3 behind CloudFront. A production Python HTTP API runs on EC2 behind an Application Load Balancer. SQS carries generation work to Lambda, which calls Bedrock and commits the result to DynamoDB. Cognito owns credentials. EC2 and Lambda coexist because interactive API traffic and slow background generation have different scaling needs.

| Decision | Proposed choice | Reason and tradeoff |
|---|---|---|
| API runtime | Python FastAPI and a production ASGI server | Reuse existing Python generation code; create a real HTTP service rather than treating the Lambda handler as an EC2 server |
| API placement | EC2 Auto Scaling Group, desired/minimum 2 and maximum 3 | Demonstrates actual load distribution and replacement; costs more than one instance |
| Worker | Python Lambda, SQS event source | Existing handler is a starting point; long model work does not occupy an API connection |
| Persistence | DynamoDB on-demand, one application table | Predictable key-based access for profiles, jobs, history, quotas, and dispatch records |
| Identity | Cognito User Pool and public OAuth app client | Application stores no passwords or password hashes of its own |
| Queue | SQS Standard plus dead letter queue | Independent jobs need no ordering; application supplies duplicate safety |
| Durable handoff | DynamoDB transaction plus outbox publisher | Avoid a lost-job window between writing a job and sending its queue message |
| Infrastructure | CloudFormation with SAM for Lambda packaging | One AWS-native declarative path; parameterize environments and identifiers |
| Initial region | us-east-1 pending preflight | Keep application resources together; prohibit implicit cross-region fallback |

An entirely serverless alternative is CloudFront/S3, API Gateway, API Lambda, Cognito, SQS, worker Lambda, DynamoDB, and Bedrock. It removes EC2, ALB, and NAT baseline charges and is a reasonable choice for this traffic level. The main proposal retains EC2 and ALB to satisfy the stated learning goal. Do not put API Gateway in front of ALB solely to add another service.

## Network and delivery

Use a VPC with two availability zones, private application subnets, an internal ALB, and no public IPs on API instances. CloudFront connects to the ALB through a VPC origin; the selected region/account must support this feature. The VPC needs an internet gateway for VPC-origin setup, although origin requests do not route through it. Allow ALB ingress from the CloudFront VPC-origin service security group, and application-port ingress only from the ALB security group. See [CloudFront VPC origins](https://docs.aws.amazon.com/us_en/AmazonCloudFront/latest/DeveloperGuide/private-content-vpc-origins.html).

For the nightly environment, one NAT gateway in a public subnet provides outbound access for instance bootstrap, Cognito signing-key retrieval, SSM, and telemetry. Both application subnets use it; this creates a single-AZ dependency and possible cross-AZ transfer charges. For persistent AZ resilience, provide egress per AZ or design and test an endpoint-based alternative. Add S3 and DynamoDB gateway endpoints; do not assume these cover Cognito JWKS, SSM, CloudWatch, or every other endpoint. Worker, publisher, and reconciliation Lambdas do not need VPC attachment.

Browser traffic uses HTTPS through the default CloudFront hostname. P0 uses private HTTP from CloudFront's VPC origin to ALB and from ALB to EC2; this is not end-to-end TLS. If end-to-end TLS is required, make origin DNS/certificates and backend TLS an explicit release requirement before exposing real user data. A custom viewer domain uses an ACM certificate in us-east-1; an ALB TLS certificate belongs in the ALB's region. Domain purchase and origin TLS are separate review choices.

| CloudFront behavior | Origin and required handling |
|---|---|
| Static files | S3 REST origin, Block Public Access enabled, Origin Access Control, bucket permission scoped to the distribution |
| `/api/*` | VPC origin to internal ALB; allow needed HTTP methods; managed CachingDisabled; forward Authorization and required request headers/query strings |
| `/config.js`, `/index.html`, login callback shell | Short/no caching so account, API, and Cognito configuration cannot remain stale |
| Versioned JS/CSS | Long cache with immutable content-hashed release paths |

API responses, including errors, return `Cache-Control: no-store`. Explicitly forward Authorization: choosing CachingDisabled alone does not configure origin header forwarding. Use a suitable origin request policy that forwards viewer headers except Host, including Authorization. Keep custom static error handling from turning `/api/*` errors into HTML. Serve an actual callback page or a narrowly scoped route rewrite. References: [S3 Origin Access Control](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-s3.html), [CloudFront cache policies](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/using-managed-cache-policies.html).

Same-origin browser API calls avoid production cross-origin complexity. Local development may allow only the configured localhost origins, with Authorization, Content-Type, and Idempotency-Key headers. CORS never substitutes for authentication.

## Identity and authorization

Provide an Inkling sign in entry page that redirects to Cognito managed login. Configure verified email registration/recovery, an explicit password policy, a public app client without a client secret, and exact callback/logout allowlists. Use authorization code grant with PKCE S256, state, and an OIDC nonce. Keep the PKCE verifier and redirect state only as long as the flow requires. See [Cognito PKCE](https://docs.aws.amazon.com/cognito/latest/developerguide/using-pkce-in-authorization-code.html).

Store access/refresh tokens in memory in P0. A reload can redirect through Cognito's existing login session; it must not recover tokens from a plain localStorage cache. Remove authorization codes from browser history after exchange. Clear tokens, pending requests, rendered private data, and speech on logout; revoke refresh tokens where supported and clear the managed-login session. Set access token lifetime to 5 minutes. Offline JWT verification can accept an already-issued access token until expiry after logout; immediate server-side revocation would require a checked denylist or session service and is not claimed by P0.

The EC2 API verifies signature against the user pool's JWKS, issuer, expiry, token type `access`, expected app client `client_id`, and required custom scopes. Reject ID tokens as API credentials. Cache keys with bounded refresh and support key rotation; fail closed if verification cannot complete. Set `inkling/read` and `inkling/write` resource-server scopes deliberately. Derive the owner from verified `sub`; ignore or reject any submitted `userId`. See [Cognito JWT validation](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-tokens-verifying-a-jwt.html).

Cognito stores salted password hashes. DynamoDB stores a minimal profile keyed by `sub`, preferences, and counters; it need not duplicate email. Names entered as creative inputs remain private content. Passwords cannot be recovered; forgotten passwords use a reset flow. See [Cognito password handling](https://docs.aws.amazon.com/cognito/latest/developerguide/managing-users-passwords.html).

Profiles and stories must remain readable to support the application. Protect them with encryption and access controls; hashing all database fields would prevent recovering their original text. Password hashing belongs in Cognito, while content encryption belongs in the storage and transport design.

## API contract

Base path: `/api/v1`. Successful and failed responses include a correlation ID. Public config contains region, Cognito pool/client/domain, callback URLs, and API base path only; these are identifiers, not credentials.

| Method and route | Contract |
|---|---|
| `GET /healthz` | Internal ALB health endpoint; process/configuration readiness only, no Bedrock calls or repeated database probes; no private diagnostics |
| `GET /api/v1/me` | Authenticated profile and current allowance; idempotently initializes a profile if needed |
| `POST /api/v1/jobs` | Requires write scope and Idempotency-Key; strict input validation; atomic admission; returns 202 with `jobId`, status, `statusUrl`, and creation time |
| `GET /api/v1/jobs/{jobId}` | Owner-scoped job, status, safe failure code, and completed result ID; 200 for a known failed job, 404 for missing/other-owner IDs |
| `GET /api/v1/jobs?cursor=...&limit=20` | Newest-first owner job list, including unfinished jobs for refresh recovery |
| `GET /api/v1/creations?cursor=...&limit=20` | Newest-first owner creations with opaque pagination cursor |
| `GET /api/v1/creations/{id}` | Owner-only title, text, creative parameters, and timestamp |
| `DELETE /api/v1/creations/{id}` | Owner confirmation in UI; transaction removes creation and marks job result deleted; 204 on repeat deletion by the same owner |

```json
{
  "name": "Anya",
  "theme": "a rainy bookshop",
  "mood": "cozy",
  "format": "poem",
  "length": "short",
  "tone": "gentle",
  "style": "lyrical",
  "perspective": "first"
}
```

```json
{
  "jobId": "01EXAMPLE_SORTABLE_JOB_ID",
  "status": "QUEUED",
  "statusUrl": "/api/v1/jobs/01EXAMPLE_SORTABLE_JOB_ID",
  "createdAt": "2026-12-02T15:00:00Z"
}
```

```json
{
  "error": {
    "code": "QUOTA_EXCEEDED",
    "message": "You have reached today's generation allowance.",
    "requestId": "example-correlation-id"
  }
}
```

Error mapping: malformed JSON/non-object body 400; missing/invalid credentials 401; insufficient scope 403; missing/other-owner resource 404; changed payload with reused key 409; oversized body 413; unsupported media type 415; schema/enum/string violations 422; quota/rate limit 429 with Retry-After; paused admission, unavailable persistence, or overloaded admission 503. Distinguish transaction contention from quota rejection before choosing the public response.

Enforce the 8 KiB byte limit before JSON parsing. Reject unexpected properties and wrong types; trim whitespace without silently truncating Unicode strings. Input strings and enum defaults match PRD. Bound result text to 32 KiB UTF-8 and title to 200 characters; handle invalid/empty/truncated model output explicitly.

The client creates a random idempotency key for each intentional submission, retains it for transport retries, and creates a new key for Regenerate. Normalize validated defaults, hash the canonical payload, and scope the idempotency lookup to the authenticated user. Same key/hash returns the same current job without consuming quota again; same key/different hash returns 409. Keep the logical record valid for at least 24 hours and check expiry explicitly even if TTL cleanup has not run.

## DynamoDB access model

Use a table with string partition/sort keys `PK` and `SK`, point-in-time recovery, encryption, and Streams `NEW_AND_OLD_IMAGES`. IDs are server-generated sortable ULIDs; both job and creation use the same ID. Never use user-supplied timestamps to order records.

| Record | PK | SK | Important attributes |
|---|---|---|---|
| Profile | `USER#<sub>` | `PROFILE` | preferences, activeJobs, createdAt |
| Job | `USER#<sub>` | `JOB#<id>` | status, inputs, attempts, leaseOwner, leaseUntil, version, deadlineAt, resultDeleted, repair index fields |
| Creation | `USER#<sub>` | `CREATION#<id>` | title, text, parameters, createdAt |
| Idempotency | `USER#<sub>` | `IDEM#<keyHash>` | payloadHash, jobId, expiresAt |
| User day quota | `USER#<sub>` | `QUOTA#<UTCdate>` | admittedCount, expiresAt |
| Environment day quota | `ENV#<stage>` | `QUOTA#<UTCdate>` | admittedCount, expiresAt |
| Dispatch outbox | `OUTBOX#<id>` | `META` | ownerSub, jobId, schemaVersion, state, dispatchVersion, repair index fields |

A sparse repair GSI uses `repairPK` and `repairSK`. Pending outbox items have `repairPK=OUTBOX#PENDING#<shard>` and sort by next repair time plus ID. Active jobs have `repairPK=JOB#ACTIVE#<shard>` and sort by the next lease/deadline check time. Use four deterministic shards initially. Remove index fields when an item no longer needs repair. The scheduled reconciler queries each bounded shard; it does not scan all users or all history. GSI reads are eventual, so repeat sweeps and use a strongly consistent base-item read plus conditions before acting.

History queries use `PK=USER#<verified-sub>` and sort-key prefixes, reverse order, and bounded limits. The user partition is a data model boundary enforced by the API; a shared EC2 IAM role does not automatically enforce per-user DynamoDB isolation. Bind/decode cursor keys against that same owner and expected key prefix; reject tampered or cross-owner cursors. No public `Scan` endpoint.

TTL is cleanup for idempotency/quota/finished dispatch records, not authorization, quota reset, or job scheduling. Expired rows may remain for days, so application logic checks time. Keep a non-sensitive terminal job tombstone after creation deletion to prevent duplicate resurrection. See [DynamoDB TTL behavior](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html).

## Reliable admission and dispatch

1. Authenticate, validate, canonicalize inputs, and check the owner-scoped idempotency record first.
2. Read the admission-enabled setting with a cache bounded to 30 seconds. Reject when paused.
3. Use one DynamoDB transaction to create the job, idempotency record, and PENDING outbox; increment user/day and environment/day admitted counters under their limits; increment profile activeJobs only when below 2. Each affected item appears once in the transaction, with its condition attached to that operation.
4. Return 202 only after the transaction succeeds. If the network response is lost, the same key recovers the existing job.
5. A Streams-triggered publisher Lambda selects PENDING outbox inserts/updates, sends a minimal SQS message, then conditionally marks the same dispatch version SENT and removes its pending repair index fields.
6. If send fails, leave PENDING and fail that stream record. If send succeeds but marking fails, delivery can repeat; worker idempotency absorbs it.
7. A one-minute EventBridge schedule runs reconciliation to redispatch overdue PENDING outbox records. This recovers from prolonged publisher outages and finite stream retention without relying only on stream replay.

Queue messages contain `schemaVersion`, `jobId`, `ownerSub`, `dispatchVersion`, and a correlation ID, not plaintext credentials or duplicated creative input. Worker loads the authoritative job and checks ownership/version/status before processing. Restrict queue writers to publisher/reconciler roles. Configure stream failure handling, bounded publisher retries, and an on-failure destination; alarm on stream iterator age and failed dispatches.

This design intentionally pays for a few small synchronous database writes at admission. It moves model invocation and result persistence to a bounded consumer; it does not promise zero database traffic from the frontend API. References: [AWS transactional outbox pattern](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html), [DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html), [Streams and Lambda](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Streams.Lambda.html).

## Job processing and recovery

```mermaid
stateDiagram-v2
    [*] --> QUEUED: Atomic admission
    QUEUED --> PROCESSING: Conditional leased claim
    PROCESSING --> COMPLETED: Atomic result commit
    PROCESSING --> QUEUED: Retryable failure
    PROCESSING --> FAILED: Permanent error or attempts exhausted
    QUEUED --> FAILED: Deadline exceeded
    PROCESSING --> QUEUED: Expired lease repaired
    COMPLETED --> [*]
    FAILED --> [*]
```

| Worker setting | Proposed initial value |
|---|---|
| Lambda timeout/memory | 90 seconds / 512 MiB; verify against measured model latency |
| SQS visibility timeout | 540 seconds with batching window 0; recompute if Lambda timeout changes |
| Event source | Batch size 1; `ReportBatchItemFailures` enabled; maximum concurrency 2 |
| Reserved concurrency | 2 for the generation worker; separate functions have separate limits |
| Job lease | 120 seconds with unique leaseOwner and monotonic version |
| Bedrock request | Connection/read timeouts bounded within the invocation; one SDK attempt per claimed processing attempt |
| Application attempts | Maximum 3 claims that may invoke Bedrock, durably counted before each call |
| Queue redrive | maxReceiveCount 5; source retention 4 days; DLQ retention 14 days |
| Job deadline | 30 minutes after admission; reconciler fails overdue active jobs |

The queue and worker are in the same region. AWS recommends visibility at least six times the function timeout and supports reporting only failed records rather than replaying a successful batch. See [SQS event-source configuration](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html) and [partial batch failure handling](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-errorhandling.html).

A conditional claim moves QUEUED to PROCESSING, increments attempts/version, and records leaseOwner/leaseUntil. Completed/failed jobs are no-ops on redelivery. A live lease prevents another invocation from calling the model concurrently. A stale invocation can commit only if its leaseOwner and version still match and its lease/deadline has not expired.

On success, a single transaction inserts the creation if absent, marks the claimed job COMPLETED, removes its repair fields, and decrements the owner's activeJobs exactly once. Permanent failure uses an equivalent terminal transaction without a creation. A transient error conditionally returns the job to QUEUED and reports the record failed so SQS can retry. Do not decrement activeJobs during a retry.

The reconciler handles expired leases with a conditional version change and renewed PENDING outbox dispatch. It also converts deadline/attempt-exhausted jobs to FAILED and releases activeJobs once. This covers a duplicate being acknowledged while another invocation holds a lease and later crashes. A DLQ alarm triggers operator inspection; deadline repair prevents permanent UI waiting even when the source message is gone. Never blindly redrive old messages into successful or deleted jobs.

At most one creation is committed per job. Exactly-once Bedrock billing is not guaranteed: a crash after the model returns but before commit can cause another paid invocation. The persisted three-attempt cap bounds this exposure; record invocation counts and token usage without logging content.

Deletion applies to completed results only in P0. In one transaction delete the creation and set the terminal job's resultDeleted flag. Job status stays terminal and history/get APIs do not expose its old text. Backup/log/queue retention can retain historical copies until their retention periods expire; do not promise immediate physical erasure from backups.

## Bedrock and content safety

Choose one real model ID or inference-profile ARN after an authorized account smoke test. `BEDROCK_REGION` and `MODEL_ID` must control the actual client/call, with no hardcoded candidate loop. AWS currently enables access to many models by default subject to permissions and provider prerequisites; do not copy the old blanket instruction to request access manually. Cross-region profiles may require destination-region permissions and move processing across regions; review that explicitly. See [current Bedrock model access](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html).

Preserve current prompt controls and intended approximate lengths. Start with output caps around 768 tokens for short and 1536 for long, then tune against the selected model. Treat a token-limit stop, empty output, refusal, or unsafe output as a specific outcome rather than silently claiming a complete piece. Parse a title/body defensively without rendering HTML.

Configure a versioned Bedrock Guardrail with supported content filters and verify compatibility with the chosen model. Pass its identifier/version to Converse, handle interventions as safe terminal failures, and keep full prompt/output tracing disabled in application logs. A system prompt helps tone but cannot guarantee safety; retain adversarial fixtures and manual sampling. See [Converse guardrail configuration](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-use-converse-api.html).

## Scaling and browser behavior

ALB checks `/healthz`, routes only to healthy targets, and drains targets during replacement. Use an ASG launch template with immutable release artifact identifiers, encrypted EBS, IMDSv2, a scoped instance profile, service restart policy, and no SSH ingress. Bootstrap failure must fail instance readiness. Configure instance refresh with healthy capacity maintained; verify rollback to the previous template/artifact.

API instances remain stateless. Scale API count by measured CPU or ALB requests per target; validate the threshold with load tests. Scale worker concurrency against Bedrock quota and observed latency independently. Raising API capacity does not raise the AI generation budget. User/day and environment/day admission counters remain shared in DynamoDB across both instances.

The browser polls after roughly 2 seconds, backs off toward 10 seconds with jitter, pauses while hidden/offline, and resumes on visibility/reconnection. At 120 seconds show background-work guidance and history rather than spinning indefinitely. Abort requests on logout/navigation. Session expiry retains non-sensitive form data and resumes the same job after login. Derive displayed metadata from saved request/result values, not controls that changed while waiting. Provide instant reveal/reduced motion and disable speech gracefully when unsupported.

## IAM and configuration

| Principal | Allowed responsibilities |
|---|---|
| EC2 API role | Needed DynamoDB item/query/transaction operations on application table/indexes; read scoped config/artifacts; SSM and scoped telemetry; no Bedrock or queue-consumer rights |
| Publisher role | Read this table stream and pending outbox state; send to generation queue; update matching dispatch state; scoped logs and failure destination |
| Worker role | Receive/delete/change visibility on generation queue; scoped job/result/quota-counter transactions; invoke selected Bedrock model/profile and guardrail; scoped logs/metrics |
| Reconciler role | Query repair index, conditional repair transactions, dispatch messages; scoped logs/metrics |
| CloudFront | Read static bucket through its distribution-scoped bucket policy and reach the approved VPC origin |
| Deployment role | Create/update named stack resources and pass only designated roles; never use app execution roles as broad administrators |

Restrict resource ARNs and actions. Inference-profile IAM must include required model destination resources; do not paste old model ARN examples. Use temporary credentials/roles for deployments and instance profiles/Lambda roles at runtime. Cognito app clients are public and need no Secrets Manager secret. Use SSM Parameter Store for nonsecret runtime settings; introduce Secrets Manager only when a real server-side secret exists. Default service-managed encryption is sufficient initially; customer-managed KMS keys require a reason, permissions, and cost review.

## Operations and recovery

Emit structured request/job/correlation IDs, state transitions, attempt counts, latency, safe error class, and token counts. Exclude Authorization headers, OAuth codes, passwords, names, themes, prompts, and output. Set 14-day log retention. Keep health logs low-volume.

CloudWatch dashboard/alarms cover ALB healthy hosts/5xx, API errors/latency, ASG replacements, queue age, DLQ messages, worker errors/throttles, dispatch failures/iterator age, reconciliation failures, DynamoDB throttling, and Bedrock denial/throttling. Suggested queue-age alarm: over 120 seconds for two periods; any DLQ message alerts the operator through SNS. Subscription confirmation is an operator step.

Admission flag changes stop new generation within 30 seconds while preserving reads; worker concurrency can be paused separately during an incident. Budget notifications are delayed and are not a spending ceiling. Quotas do not stop fixed EC2/ALB/NAT charges. See [AWS Budgets timing](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html).

Back up through DynamoDB PITR and versioned static/artifact storage. Restore creates a new table: pause admission/consumption, restore, reconcile job/creation/outbox state and counters, repoint configuration, and validate isolation before reopening. Do not automatically replay all restored outbox records into Bedrock. Keep deletion tombstones and document backup retention. Demonstrate proposed RPO/RTO using a disposable fixture restore.

Before release, capture account ID privately, stack outputs, artifact version, model/profile, guardrail version, quotas, gross cost estimate, operator alert destination, and teardown/retention choices. No infrastructure or policy examples in this proposal have been applied.
