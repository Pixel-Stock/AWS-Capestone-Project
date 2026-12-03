# Inkling build order and operating cost

Status: proposal for review, 2 December 2026. This is an implementation sequence for one evening after approval, not a sprint plan or a deployment performed during this review.

## Prerequisites and first decisions

Before deployment, verify the new account's active plan, credits, payment status, eligible services, regional quotas, and Bedrock model/guardrail access. Confirm the intended account with STS using temporary credentials; keep the account identifier out of public frontend artifacts. Secure root access with MFA and use a separate deployment identity.

The owner needs to choose a gross monthly budget, region, managed-login experience, and whether the environment stays online. The provisional choices are in [the review index](README.md#decisions-for-manual-review). Do not upgrade an account plan, purchase a domain, or create paid infrastructure just to resolve an assumption in these documents.

Test the actual model/profile first once implementation and AWS use are authorized. A deployed UI cannot compensate for denied model access. Verify EC2 instance capacity, VPC-origin support, Cognito callback behavior, and the quoted pricing region before spending time on optional features.

## Evening sequence

Time boxes are engineering estimates assuming an available AWS account and someone comfortable with deployment. The full P0 design includes real recovery and authorization work; 8 to 12 hours or more is plausible from this starting point. Account/provider activation and infrastructure propagation can extend that. Complete gates in order and carry unfinished gates forward honestly if the evening ends.

| Order | Approximate focused time | Deliverable | Exit evidence |
|---|---|---|---|
| 1 | 30 to 45 min | Account/region/model/budget preflight, agreed architecture parameters | Authorized smoke request, verified model/profile and documented gross budget |
| 2 | 45 to 75 min | Shared Python generation code, schema, mocked API contract | Input/prompt/error behavior tests pass without live AI calls |
| 3 | 60 to 90 min | Cognito login flow, JWT validation, owner-scoped DynamoDB history | Two-user authorization and OAuth tests pass |
| 4 | 90 to 150 min | Transactional admission, outbox publisher, SQS/DLQ worker, reconciliation | Queue outage/duplicate/crash tests pass; durable job transitions demonstrated |
| 5 | 60 to 90 min | Browser job lifecycle, private history/delete, preserved creative controls | Mocked browser journey including refresh/session expiry passes |
| 6 | 90 to 150 min | Declarative network, EC2/ALB, CloudFront/S3, roles, alarms and deploy artifacts | Real HTTPS journey, private origins, two healthy targets, correct no-cache behavior |
| 7 | 45 to 90 min | Live smoke, failover/restore/rollback evidence, cost/resource inventory | P0 release gate and operating runbook reviewed |

Infrastructure can be prepared during application work, but deploy dependent resources only after the needed configuration exists. The current request authorizes the planning documents; a later implementation request is needed before these steps begin.

If time is tight, defer Polly, public sharing, pipeline automation, and the custom domain. Do not drop authentication, authorization tests, durable dispatch, duplicate protection, or spend controls and still call it the P0 release. A temporary single-instance milestone can prove the flow, but it does not satisfy the two-target load balancing requirement.

## AWS service map

| Service | Core responsibility | Evidence of useful integration |
|---|---|---|
| S3 | Private static frontend, release artifacts | Assets served only through approved access; previous release retrievable |
| CloudFront | Public HTTPS and static caching; route API to VPC origin | Browser loads assets and reaches uncached authenticated API |
| EC2 | Stateless Python HTTP API | Real authenticated job/history requests reach instances |
| Elastic Load Balancing ALB | Health-aware distribution across API nodes | Both targets handle requests; unhealthy target removed |
| EC2 Auto Scaling | Maintain/replace API capacity | Terminated instance replaced from launch template |
| VPC | Private origins, routing, security groups, egress | No direct public origin access; outbound dependencies function |
| Cognito | User Pool, credentials, verification, recovery, OAuth | Actual sign-up/reset/login and valid tokens |
| DynamoDB | Profiles, private creations, jobs, quotas, durable outbox | Owner-key queries and atomic transitions; recovery enabled |
| DynamoDB Streams | Notify publisher of pending dispatch | Outbox insertion produces queue message |
| SQS | Buffer generation and isolate poison messages | Queue backlog, bounded consumption, and DLQ test |
| Lambda | Publisher, generation worker, reconciliation | Independent invocations with scoped IAM and measured retries |
| Bedrock and Guardrails | Generate work and enforce configured content filters | Real model output plus safe intervention test |
| EventBridge | Periodic recovery sweep | Pending dispatch/expired lease/deadline repaired |
| IAM | Least-privilege workloads and temporary deployment access | Denied unnecessary actions; no application access keys |
| CloudWatch | Logs, metrics, dashboard, alarms | Diagnose a job using identifiers without logging its private content |
| SNS | Operator fault notifications | Confirmed operator subscription receives a test alert |
| Systems Manager | Session Manager administration, runtime configuration | Admin access without inbound SSH; scoped parameters read |
| CloudFormation and SAM | Reproducible infrastructure and Lambda packaging | New environment and application rollback demonstrated |
| AWS Budgets | Spend visibility and notifications | Thresholds and destination configured; owner understands delay |

These are the intended roles of an AWS learning deployment. A deployed resource counts as integrated only when its exit evidence exists. Streams is part of DynamoDB and Auto Scaling is EC2 capacity management; do not inflate a portfolio service count by treating every subfeature as an unrelated system.

## Additional services with a purpose

| Priority | Addition | Requirement that justifies it | Cost or dependency to review |
|---|---|---|---|
| P1 | WAF | Abuse filtering/rate rules on CloudFront or Cognito | Rule/request charges; account-level quotas still needed |
| P1 | CloudTrail trail to private S3 | Durable audit of infrastructure/security changes | Retention and event selection; do not log unnecessary high-volume data events |
| P1 | Route 53 and ACM | Custom domain and any required origin TLS | Domain/hosted-zone charges, regional certificate placement and DNS validation |
| P1 | CodePipeline, CodeBuild, CodeConnections | Repeated deployments from a repository with tests and a release approval | Connection authorization, build charges, artifact access; do not add a pipeline before one manual deployment works |
| P1 | Polly | Consistent downloadable speech across browsers | Voice selection, synthesis charges, private audio storage and deletion |
| P1 | SES | Production email sending/custom branding for verification or notifications | Sender verification, sandbox/access limits, deliverability and messaging consent |
| P1 | X-Ray or OpenTelemetry integration | Follow latency across API and workers when logs are insufficient | Trace propagation, sampling cost, private-data scrubbing |
| P2 | KMS customer-managed keys | Explicit audit/control requirement for encryption keys | Key/request charges and additional IAM complexity |
| P2 | Secrets Manager | A real server-side credential such as an external integration | No need for a secret for Cognito public client IDs or IAM role credentials |
| P2 | Step Functions | Multi-stage jobs such as generate, moderate, translate, synthesize | State-transition cost and workflow complexity; one generation task already fits SQS/Lambda |
| P2 | ECR with ECS/Fargate | A deliberate container deployment requirement | Alternative to the EC2 API deployment, not an additional copy of the same API |
| P2 | ElastiCache | Measured read bottleneck that caching can solve | Idle cluster cost and invalidation complexity; DynamoDB queries are adequate initially |
| P2 | RDS/Aurora | A real relational/reporting requirement | Another database adds migration, credential, networking, and fixed costs; login alone does not require it |

Do not introduce OpenSearch, EKS, Redshift, or extra databases merely to maximize a service list. The core proposal already offers networking, identity, compute, event-driven processing, storage, monitoring, and deployment experience.

## Baseline cost illustration

Use gross USD before credits, free-plan allowances, tax, and currency conversion. These calculations use 730 hours/month and public AWS rate examples checked on 2 December 2026. Reprice the chosen region and account in the AWS calculator before implementation; these figures are a partial infrastructure baseline, not a quote or total application bill.

| Component | Illustration | Monthly calculation |
|---|---|---|
| Two Linux t3.micro API instances in us-east-1 | $0.0104 per instance-hour | `2 × 730 × 0.0104 = $15.18` |
| One ALB in us-east-1 | $0.0225/hour, plus usage-based LCU charges | `730 × 0.0225 = $16.43` plus LCU |
| One NAT gateway | AWS example rate $0.045/hour, plus processing | `730 × 0.045 = $32.85` plus bytes |
| One NAT public IPv4 address | $0.005/hour | `730 × 0.005 = $3.65` |
| Two 8 GiB EBS volumes | Illustrative gp3 rate $0.08/GB-month | `16 × 0.08 = $1.28` |
| Partial one-NAT baseline | Sum of preceding line items | Approximately **$69.39/month**, before all usage and omitted services |
| Second NAT plus its IPv4 for persistent per-AZ egress | Same example rates | Approximately **+$36.50/month**, plus processing |

Rates are sourced from [EC2 T3 prices](https://aws.amazon.com/ec2/instance-types/t3/), [ALB pricing examples](https://aws.amazon.com/elasticloadbalancing/pricing/), [NAT and IPv4 pricing](https://aws.amazon.com/vpc/pricing/), and [EBS pricing examples](https://aws.amazon.com/ebs/pricing/). NAT and gp3 examples illustrate published rates; confirm exact regional values. Internal ALB and private EC2 avoid their own public IPv4 addresses in this design.

The one-NAT components are roughly $0.095/hour averaged from that baseline, or about $0.76 for eight hours, before all usage charges, billing minimums, and retained resources. Leaving them running for a month changes the result substantially. Three-instance scaling also increases the baseline.

Additional billable items include ALB LCUs, Bedrock input/output tokens and retries, Guardrails, Lambda, DynamoDB requests/transactions/streams/storage/backups, SQS, CloudFront plan or usage, S3 requests/storage, Cognito plan/features, monitoring/alarms/logs, SNS, NAT processing, data transfer, T3 surplus CPU credits where applicable, and any optional services. Verify current eligible allowances rather than assuming the historical TDD's free-tier tables apply.

Estimate AI spend separately: `model attempts × (average input tokens × input price + average output tokens × output price)`, with prices converted to the provider's billing unit. Add guardrail usage separately. Record the selected model's current price after preflight; the existing code and prose disagree on which Nova variant is used. At the proposed 100 admitted jobs/day and three-attempt limit, up to 300 application model attempts/day are possible, plus separately authorized smoke tests. That is a technical cap, not an approved spending allowance.

Create budget notifications at reviewed actual/forecast thresholds, use tags such as Project/Environment/Owner, and check credits separately. Budget alerts can arrive after spend occurs; they do not stop idle EC2, ALB, or NAT charges. See [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html).

## New account migration

1. Inventory the old endpoint, assets, configuration, model/profile, and any retrievable data exports. Repository files are the available source; do not depend on access to the closed account.
2. Deploy a new development stack with new names/ARNs, buckets, User Pool, roles, queue URLs, and a fresh DynamoDB table. Parameterize every account-dependent value.
3. Use versioned artifacts and deployed public config. Remove the hardcoded old Function URL from the production client during implementation; confirm the browser sends no requests to it.
4. If old gallery records can be exported, keep them in restricted staging until ownership is established. Shared `PK=GALLERY` records cannot safely be assigned to new accounts merely by matching an entered name or email.
5. Existing Cognito-style passwords cannot be read back; this repo has no user accounts to migrate. Use verified account creation/reset or a separately designed supported migration process if another identity source is discovered.
6. Verify login, generation, private history, deletion, alerts, target failover, and cost controls on the new hostname. Only then update the public README/demo link or custom DNS.

## Rollback and recovery

Keep the previous static release, launch-template/application artifact, Lambda versions, and infrastructure change set. Roll back application code using compatible API/data contracts; never delete the live data table to roll back code. Pin frontend and API versions together where contracts change. Pause new admission before rolling back a broken writer or queue consumer.

The closed former-account deployment is not a dependable rollback target. For a fresh migration, rollback means retaining data while restoring the previous healthy release in the new account, or temporarily serving a maintenance page. PITR restores are separate from application rollback and require the reconciliation procedure in TRD.

## Shutdown and retained data

Before shutdown, pause admission, drain or explicitly fail outstanding jobs, and export any data the owner wants to keep. Review the infrastructure deletion plan. Remove EC2 capacity, ALB, NAT gateways, allocated public addresses, unused EBS volumes, and other hourly resources. Stopping EC2 alone leaves ALB/NAT/storage charges running.

Choose deliberately whether to retain DynamoDB backups/table, Cognito identities, private S3 artifacts, queues/DLQs, and logs; retained resources may still cost money. Use Retain policies for valuable data and explicit retention/lifecycle settings. A full account deletion is not required for environment teardown.

Confirm the stack deletion result and inventory all tagged resources, then inspect billing after usage has arrived. No teardown command or AWS mutation has been run as part of this review.
