# Inkling ✦

**AI-powered poems, stories, and read-aloud narration.** Inkling is an AWS capstone project that turns a writing prompt into an original piece and lets each account build a private library over time.

## [Open the live app on Amazon CloudFront](https://d1fozl1svxxpkg.cloudfront.net/)

1. Choose **Create an account** or **Sign in**. Use your Inkling account for generation, history, and schedules.
2. Enter a theme of up to **100 characters** and, optionally, a name or dedicatee of up to **60 characters**. Choose a mood, poem or story, and length, then select **Create**.
3. Select **Listen** on a piece to hear Amazon Polly narration. **Your writing** lets you reopen pieces saved to your account.
4. Open **Daily Story** to set up recurring writing. Each account can save up to five schedules. A new schedule defaults to a poem at **7 a.m. in your browser’s time zone**. Choose a time, time zone, poem or story, and a daily, weekday, or weekly frequency. Turn on email to send the piece to your verified account address.

## Architecture

**On-demand writing.** CloudFront serves the website from S3. Amazon Cognito handles sign-in, and API Gateway validates the access token. The Python Lambda backend calls Groq to generate the piece and saves it to the account’s DynamoDB history before returning it.

**Scheduled writing and email.** EventBridge Scheduler wakes a dispatcher Lambda each minute. The dispatcher finds due schedules in DynamoDB and places generation jobs on SQS. A worker Lambda generates each piece, saves it to private history, archives it in S3, and submits opted-in email to SES. The delivery-tracking update included in this repository uses the **EventBridge default event bus** to apply SES outcomes to history. A mail-server acceptance event confirms that the receiving server accepted the email. Inbox placement is handled by the recipient’s email provider.

**Narration.** The speech endpoint calls Amazon Polly for a neural voice and caches the MP3 in private S3 storage. The browser plays it through a short-lived signed URL. Browser narration is available for longer pieces or when Polly is unavailable.

```mermaid
flowchart LR
    Browser[Inkling in the browser] --> CDN[CloudFront]
    CDN --> Site[S3 website files]
    Browser --> Cognito[Cognito sign-in]
    Browser --> API[API Gateway]
    API --> Feature[Feature Lambda]
    Feature --> Writer[Writer Lambda]
    Writer --> Groq[Groq inference API]
    Feature --> DB[DynamoDB schedules and private history]
    Feature --> Polly[Amazon Polly]
    Feature --> Assets[Private S3 story and audio storage]
    Scheduler[EventBridge Scheduler] --> Dispatcher[Dispatcher Lambda]
    Dispatcher --> DB
    Dispatcher --> Queue[SQS job queue]
    Queue --> Worker[Worker Lambda]
    Worker --> Writer
    Worker --> DB
    Worker --> Assets
    Worker --> SES[Amazon SES]
    SES -. delivery tracking update .-> Bus[EventBridge default event bus]
    Bus -.-> Tracker[Delivery tracker Lambda]
    Tracker -.-> DB
```

## AWS services used

| Service | Role in Inkling |
| --- | --- |
| **Amazon CloudFront** | Public HTTPS URL and cached delivery of static website files. |
| **Amazon S3** | Stores frontend assets and Lambda packages, with private storage for scheduled stories and cached narration. |
| **Amazon Cognito** | User registration, sign-in, verified email addresses, and account identity. |
| **Amazon API Gateway** | Authenticated HTTP API for generation, account history, schedules, and speech. |
| **AWS Lambda** | Runs API handlers, calls Groq, dispatches due schedules, generates background jobs, and handles delivery events in the tracking update. |
| **Amazon DynamoDB** | Stores account history and schedule settings. A due-time index lets the dispatcher find schedules that need to run. |
| **Amazon SQS** | Queues background generation jobs and moves repeatedly failed jobs to a dead-letter queue. |
| **Amazon EventBridge Scheduler** | Triggers the schedule dispatcher. |
| **Amazon EventBridge event bus** | Routes SES delivery outcomes to the tracker when the delivery-tracking update is deployed. |
| **Amazon SES** | Sends opted-in scheduled poems and stories to the account’s verified email address. |
| **Amazon Polly** | Synthesizes neural narration for poems and stories. |
| **Amazon CloudWatch** | Provides logs for troubleshooting generation, background jobs, and email requests. |
| **AWS IAM** | Defines what each Lambda and Scheduler role can access. |
| **AWS CloudFormation** | Defines the writing API and story-feature resources in versioned templates. |

Regional AWS resources are deployed in **Asia Pacific (Mumbai), `ap-south-1`**. Groq provides model inference through its external API. The Groq API key stays in the writer Lambda’s environment.

## Deployment and operations

- [Personal schedules, writing history, and SES delivery tracking](docs/personal-stories.md)
- [Initial daily story and Polly deployment](docs/story-features.md)
- [CloudFormation templates](infra/)
