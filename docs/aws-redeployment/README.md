# Inkling AWS redeployment review

Prepared for Mrugesh Mangesh Kulkarni on 2 December 2026. Status: draft for manual review. These documents propose changes; they do not authorize implementation or deployment.

Inkling can use EC2, a load balancer, S3, Lambda, SQS, DynamoDB, and Cognito together with clear responsibilities. The proposed system keeps the existing creative writing interface, adds accounts and private history, and processes generation as a background job.

## Review order

1. [Product requirements](PRD.md): what users receive, priorities, acceptance criteria, and proposed limits.
2. [Codebase assessment](CODEBASE_REVIEW.md): what exists and exactly which files need changes.
3. [Technical requirements and design](TRD.md): AWS architecture, login, APIs, database, queue processing, and failure recovery.
4. [Test driven acceptance plan](TEST_PLAN.md): scenarios to write before implementation and evidence required before release.
5. [Build order and operating cost](BUILD_PLAN.md): an evening sequence, service expansion options, migration, rollback, and teardown.

## Proposed architecture

```mermaid
flowchart TD
    Browser[Browser] --> CF[CloudFront HTTPS]
    Browser <--> Auth[Cognito managed login]
    CF -->|Static assets| S3[Private S3 bucket]
    CF -->|API via VPC origin| ALB[Internal Application Load Balancer]
    ALB --> API[EC2 Auto Scaling Group]
    API -->|Authenticate and transact job plus outbox| DB[DynamoDB]
    DB -->|Outbox inserts through Streams| Publisher[Publisher Lambda]
    Publisher --> Queue[SQS generation queue]
    Queue --> Worker[Generation Lambda]
    Worker --> Bedrock[Amazon Bedrock]
    Worker -->|Commit result and final status| DB
    Queue -->|Repeated delivery failures| DLQ[SQS dead letter queue]
    Schedule[EventBridge schedule] --> Repair[Reconciliation Lambda]
    Repair --> DB
    Repair --> Queue
    API --> Monitoring[CloudWatch logs and metrics]
    Worker --> Monitoring
    Monitoring --> Alerts[SNS operator alerts]
```

The load balancer distributes short API requests across EC2 instances. SQS buffers generation work, and Lambda controls the rate at which that work reaches Bedrock and DynamoDB. Profile, authorization, and history reads still use DynamoDB directly. A queue does not replace a database or cache.

Use services with demonstrable roles. [The service roadmap](BUILD_PLAN.md#additional-services-with-a-purpose) includes useful additions after the core flow works; a database, container platform, or workflow engine should have a requirement before it is introduced.

## Decisions for manual review

| Decision | Proposed default | Consequence |
|---|---|---|
| Hosting model | EC2 API behind ALB, Lambda generation workers | Meets the EC2 and load balancing learning objective; more fixed cost and operations than an entirely serverless deployment |
| Login | Cognito managed login reached through an Inkling sign in page | Password handling and recovery remain in Cognito |
| Data | DynamoDB with private user partitions | No relational database server to maintain |
| Queue | SQS Standard with idempotent workers and a dead letter queue | Duplicate deliveries must be safe |
| Region | Provisionally us-east-1 | Verify actual model availability and account access before building; compare Mumbai if latency or residency matters |
| Nightly environment | Two API instances, one NAT gateway | Demonstrates load balancing; outbound networking has an availability limitation |
| Persistent environment | NAT per availability zone or an explicitly designed alternative | Higher cost; remove the nightly networking limitation |
| Account and budget | Verify plan, credits, payment status, and monthly ceiling before deployment | Cost examples are gross charges before credits and tax |
| Domain | Start with CloudFront's HTTPS hostname | A purchased domain is optional |
| Old data | Fresh deployment unless accessible exports exist | Historical users/content cannot be reconstructed from this repo |

## Account expiry clarification

AWS does not close every account simply because six months have passed. Under the current Free account plan, access ends after six months or credit exhaustion, whichever happens first; the Paid plan continues with usage billing. The previous account's exact closure or suspension reason must be checked in its billing notices. See [AWS account plans](https://docs.aws.amazon.com/us_en/awsaccountbilling/latest/aboutv2/free-tier-plans.html).

## Scope of this review

The review covers every tracked source and documentation file in this workspace and its architecture image. It does not cover unrelated projects outside this folder or the old AWS account's deployed configuration. AWS documentation was checked for the proposed design; no account login, deployment, application edit, dependency installation, or live Bedrock request was performed.

The root `PRD.md`, `TDD.md`, and `HANDOFF_PROMPT.md` remain historical records. After approval, this directory should govern the redeployment; the old handoff's instruction to start building does not apply to this planning request.
