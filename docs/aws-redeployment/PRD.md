# Inkling product requirements

Version 2 proposal, 2 December 2026. Owner: Mrugesh Mangesh Kulkarni. Status: manual review before implementation.

Inkling will become an authenticated creative writing workspace where users generate poems and stories and revisit their own creations. The migration also provides hands-on AWS experience through a system whose hosting, identity, queueing, generation, storage, and monitoring have separate, useful roles.

## Goals and success criteria

| Goal | Release evidence |
|---|---|
| Redeploy independently of the former account | New-account resources and public HTTPS URL, created from documented infrastructure |
| Protect accounts and creations | Verified sign in; salted password hashes managed by Cognito; user isolation tests pass |
| Preserve the creative experience | Existing moods, formats, length and advanced controls, copy, regenerate, and listen work |
| Survive slow generation and bursts | Job receipt appears quickly; background processing continues independently of the browser connection |
| Demonstrate AWS skills | Trace one real request through EC2/ALB, DynamoDB outbox, SQS, Lambda, Bedrock, and saved history |
| Operate within an explicit budget | Cost estimate reviewed, alerts configured, quotas enabled, and teardown procedure demonstrated |

## Users and primary journey

The primary user is a registered reader or writer creating short personalized work. The secondary user is the project owner operating the AWS deployment and demonstrating failure recovery.

1. A visitor sees Inkling and chooses Sign in or Create account.
2. Cognito handles registration, email verification, sign in, and password reset. An Inkling login entry page explains the transition and returns users to the workspace.
3. The signed-in user selects the existing creative controls and presses Create.
4. The UI displays a queued receipt, then processing status, then the completed piece. It preserves input while waiting or showing an error.
5. The completed work is automatically saved to private history. The user can copy, regenerate, listen, open it after a refresh, or delete it.
6. Sign out clears sensitive browser state and stops polling/audio. Another account cannot see the previous user's content.

Generation and history require login. The landing page can show a fixed, clearly labeled example without making an anonymous Bedrock request.

## Release priorities

P0 is the core AWS release. P1 adds resilience, operations, and selected enhancements. P2 extends the product after the core is demonstrably correct. A milestone that lacks a P0 requirement is a partial demo rather than a completed release.

| ID | Priority | Requirement and acceptance criterion |
|---|---|---|
| FR-01 | P0 | **Accounts:** users can register with email/password, verify email, sign in, reset a forgotten password, and sign out through Cognito; invalid and expired verification flows show recoverable errors |
| FR-02 | P0 | **Private access:** only a valid authenticated user can submit jobs or read/delete their records; another user receives 404 for an inaccessible resource |
| FR-03 | P0 | **Creative controls:** preserve name/theme, seven current moods, poem/story, short/long, tone, style, perspective; missing optional values use documented defaults; invalid values show validation errors |
| FR-04 | P0 | **Asynchronous generation:** Create returns a durable job identifier and visible queued/processing/completed/failed states; the browser does not hold one generation request open until Bedrock finishes |
| FR-05 | P0 | **Durable admission:** every acknowledged job either completes or reaches a visible terminal failure; a dispatch outage cannot silently lose an acknowledged request |
| FR-06 | P0 | **Safe retries:** resending the same request with the same idempotency key returns the same job; deliberate Regenerate creates a new job; duplicate queue deliveries create at most one stored result |
| FR-07 | P0 | **Private history:** newest-first, paginated history shows title, format, creation time, and saved content; refreshing or using another browser after sign in can reopen a saved creation |
| FR-08 | P0 | **Deletion:** users can delete their own completed creations after confirmation; they disappear from normal reads immediately; a delayed duplicate cannot recreate deleted content |
| FR-09 | P0 | **Result quality and actions:** display title and full text with poem line breaks/story paragraphs; copy and listen use the same content; browser speech remains available where supported |
| FR-10 | P0 | **Recovery:** a page reload can resume a known job or find it in active/recent history; temporary polling failure does not create a second generation |
| FR-11 | P0 | **Clear limits:** show daily generation allowance and explain rate limits/queue delay; rejected admission consumes no generation quota |
| FR-12 | P0 | **Useful errors:** offer recoverable actions for invalid input, session expiry, overload, model failure, and unavailable API; no AWS internals or account identifiers appear in UI errors |
| FR-13 | P0 | **Accessibility:** keyboard-accessible login/form/history/actions, visible focus, labeled fields, announced status, usable 360px layout, and reduced-motion/immediate-result mode |
| FR-14 | P0 | **Safety and privacy:** constrain input and output size; reject known unsafe prompt fixtures and handle model refusals; do not log prompt/output text or tokens; creations remain private by default |
| FR-15 | P0 | **Operator visibility:** owner can locate a request by correlation/job ID, view queue age/failures, receive alerts, pause admission, and recover a failed queue message through a documented procedure |
| FR-16 | P0 | **Reproducible deployment:** documented infrastructure rebuilds the new account deployment; previous application release can be restored without discarding saved creations |
| FR-17 | P1 | **Cloud speech:** optional Polly audio generation stored privately in S3 with authorized short-lived access and deletion cleanup |
| FR-18 | P1 | **Public sharing:** explicit opt-in publishing with unpublish and separate public read permissions; private work never enters public listings automatically |
| FR-19 | P1 | **Account deletion:** verified user can request account/data removal; specify active-job handling, Cognito removal, and backup retention before enabling it |
| FR-20 | P2 | **Export:** download a private creation as text; later consider collections/favorites only after history works |

## Proposed limits and defaults

These are adjustable product decisions for review, not observed production capacity.

| Setting | Proposed value |
|---|---|
| Name and theme | Optional strings; maximum 60 and 100 Unicode characters, matching the current backend's intended limits |
| Mood | whimsical default; adventurous, cozy, mysterious, funny, romantic, bittersweet |
| Format and length | poem default; story; short default or long |
| Tone | gentle default; dramatic or playful |
| Style | lyrical default; modern or classic |
| Perspective | first default; second or third |
| Request size | Maximum 8 KiB of UTF-8 JSON before parsing |
| User allowance | 20 newly admitted jobs per UTC day; maximum 2 active jobs per user |
| Environment allowance | 100 newly admitted jobs per UTC day; admission can be paused independently of reads |
| History | Default 20 entries per page; maximum 50 |
| Lifetime | Keep creations until user deletion; no automatic deletion of saved work in P0 |
| Operational retention | Logs 14 days; idempotency records at least 24 hours; queue payload retention specified in TRD |

The UTC reset time must be displayed in the user's local time. For India, midnight UTC is 05:30 IST. Model calls retried by the worker remain part of the original admitted job, but can still incur additional AWS charges.

## Nonfunctional requirements

| ID | Requirement | Acceptance target |
|---|---|---|
| NFR-01 | Responsive admission | p95 API receipt within 2 seconds after authentication, measured with mocked generation and a warm, healthy deployment at 5 requests/second for 60 seconds |
| NFR-02 | Generation turnaround | Aim for p95 short-piece completion within 60 seconds under light load; measure at least 20 authorized live samples separately from animation; model/queue delays may exceed this target |
| NFR-03 | Finite waiting | Active jobs older than a 30-minute deadline become a durable failure within the next reconciliation cycle, targeted within 2 minutes; browser stops frequent polling after 120 seconds and offers background recovery |
| NFR-04 | Load distribution | Two healthy EC2 API targets receive requests; loss of one target leaves new requests serviceable after health detection; clients can safely retry interrupted requests |
| NFR-05 | Data integrity | At most one saved creation per job, owner-only access, transactional final status, no silent dropped admission |
| NFR-06 | Security | HTTPS at the browser boundary, private origins, scoped IAM roles, no static AWS credentials, correct JWT validation; internal transport boundaries documented |
| NFR-07 | Cost control | Application admission caps, worker concurrency/attempt limits, budget alerts, and an explicit shutdown/retention plan |
| NFR-08 | Recovery | DynamoDB point-in-time recovery enabled; proposed RPO at most 15 minutes and RTO 2 hours, to be demonstrated by a restore drill rather than assumed |

The two-instance nightly configuration demonstrates target failover. With one NAT gateway it is not a fully resilient two-AZ production system. Full AZ resilience and a contractual availability SLA are outside tonight's release.

## Scope boundaries

P0 excludes payments, social login, custom password storage, shared public galleries, real-time collaborative editing, WebSockets, multi-region failover, Kubernetes, and a second database. It includes genuine AI output, secure identity, private persisted data, queue recovery, and observable infrastructure. No challenge article or obsolete judging criterion blocks this migration.

## Release acceptance

Release requires all P0 cases in [the test plan](TEST_PLAN.md), including two-account isolation, accepted-job recovery after a queue dispatch outage, duplicate delivery safety, instance replacement, no-cache checks, and cost/admission controls. Record the deployed account/region, artifact version, public URL, model/profile selection, test evidence, restore evidence, and known limitations.

For manual review, the main choices are the gross monthly cost, region, Cognito managed-login experience, generation caps, and whether tonight's endpoint is a temporary learning environment or a persistent public service. Implementation begins only after the owner reviews this proposal.

## Identity reference

Cognito stores password hashes with a user-specific salt rather than plaintext. The application database should store profiles and content, with Cognito's immutable user identifier linking ownership. See [Cognito password storage and recovery](https://docs.aws.amazon.com/cognito/latest/developerguide/managing-users-passwords.html).
