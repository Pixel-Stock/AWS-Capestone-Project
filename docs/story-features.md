# Inkling Daily Story and narration

The existing **Create** button generates on demand. **Daily Story** opens the latest shared piece for signed-in users. Amazon Polly narrates supported pieces when users select **Listen**. The daily email goes to one address you set in AWS.

Every day at **7 p.m. India time**, EventBridge Scheduler sends a job to SQS. A Lambda worker reads it in the background and calls the existing `inkling-groq-generator`. The worker saves the story as `daily/YYYY-MM-DD.json` in a private S3 bucket and indexes it in DynamoDB under `feed=daily` and `storyDate=YYYY-MM-DD`. It then sends the title and full story using SES if email is configured. DynamoDB records SES acceptance. SQS retries failed jobs and moves persistent failures to a dead-letter queue.

Narration defaults to Kajal, a neural Indian English voice. Joanna and Matthew are alternatives. Polly accepts up to 3,000 characters per request. Inkling uses the browser voice for longer pieces, on the local preview or if Polly is unavailable. Generated MP3s are cached in private S3 for seven days and played through five-minute signed URLs. Cache hits reuse the existing MP3. [Amazon Polly neural voices](https://docs.aws.amazon.com/polly/latest/dg/neural-voices.html)

## Deploy to the existing Mumbai environment

1. From this branch, build the Lambda package. Use a fresh output filename for each release so CloudFormation can detect the code change.

   ```sh
   python scripts/package_story_features.py inkling-story-features-v1.zip
   ```

2. In **S3 → Mumbai**, upload the ZIP to a private deployment bucket with **Block Public Access** enabled. Record that bucket name and the full object key, for example `inkling/inkling-story-features-v1.zip`. CloudFormation uses this object to install the two Lambdas. It creates a separate private bucket for daily stories and audio.
3. In **CloudFormation → Mumbai → Create stack**, upload `infra/inkling-story-features.yaml`. Name the stack `inkling-story-features`. Enter `CodeBucket` and `CodeKey` from step 2. Use `inkling-groq-generator` for `GeneratorFunctionName`. Leave `ScheduleEnabled=false` and the email fields blank for the initial test. Acknowledge the IAM capability on the review screen and submit. Wait for `CREATE_COMPLETE`.
4. Copy `StoryFeaturesFunctionName` from the new stack’s **Outputs**. Open the existing `inkling-writing-api` stack and choose **Update stack**, replacing its template with `infra/inkling-writing-api.yaml`. Use the existing generator, region, Cognito user pool, app client and frontend origin parameters. Set the new `StoryFeaturesFunctionName` parameter to the copied value. Review the changes and update. The existing `/generate` endpoint stays on the current API. The update adds protected `GET /daily` and `POST /speech` routes.
5. In `frontend/auth-config.js`, set `storyFeaturesEnabled` to `true`. Upload `index.html`, `app.js`, `style.css` and `auth-config.js` from `frontend/` to the root of the **existing website bucket** (`inkling-frontend-…`). Invalidate `/`, `/index.html`, `/app.js`, `/style.css` and `/auth-config.js` on the Inkling CloudFront distribution. Wait for **Completed**.

## Verify without sending an email

1. In **SQS → Mumbai**, open the queue identified by the stack output `StoryQueueUrl`. Choose **Send and receive messages** and submit a body in this format. Use today's date and keep `+05:30`. Queueing it in the console starts the test immediately.

   ```json
   {"scheduledTime":"2026-12-03T19:00:00+05:30"}
   ```

2. Open `ArchiveBucket` and look for `daily/<test-date>.json`. In DynamoDB, open `StoryTableName` and confirm the matching index item. Sign in to Inkling, open **Daily Story** and select **Listen**. Confirm you hear the neural voice without a “Using your browser voice” status. Generate a regular poem to verify the existing button still works.
3. If you need to test delivery after entering the addresses, resubmit that date. The worker reuses its archived text and attempts delivery only while SES acceptance is unrecorded. Another replay after acceptance skips email.

## Turn on the 7 p.m. story and email

1. In **Amazon SES → Mumbai → Verified identities**, verify the sender email address. In the SES sandbox, verify the recipient address too. For a single personal mailbox, you can verify that address and use it in both fields. [SES sandbox and production access](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html)
2. Update the `inkling-story-features` stack using its current template. Set `StorySenderEmail` and `StoryRecipientEmail` to the verified addresses and set `ScheduleEnabled=true`. Both emails can stay blank if you only want the archive and daily story screen.
3. Verify **EventBridge → Scheduler → Schedules** shows the enabled schedule with time zone `Asia/Kolkata`. After the next 7 p.m. run, confirm the new story in Inkling and in the inbox. Scheduler runs within the scheduled minute. Generation and email add processing time. [EventBridge Scheduler schedule types](https://docs.aws.amazon.com/scheduler/latest/UserGuide/schedule-types.html)

## Troubleshoot and recover

| Symptom | Check |
| --- | --- |
| No daily story appears | Check the main queue backlog, the worker's CloudWatch logs and the queue in `DeadLetterQueueUrl`. Scheduler dead-letter messages can differ from worker dead-letter messages. Recover the original `scheduledTime` and submit it to the main queue once the issue is fixed. |
| Story exists but email is missing | Check SES identities and the worker's logs. DynamoDB `emailStatus=sent` means SES accepted the message. Check your spam folder and SES delivery or bounce data. |
| `emailStatus=sending` persists | The preceding send may have succeeded. Check SES and the inbox before touching this item. If you can confirm SES never accepted it, remove just `emailStatus` in DynamoDB and resubmit the original queue message. |
| Polly falls back for a short piece | Check `/speech` in the browser network panel and the feature Lambda's logs. Confirm the frontend flag, Cognito session, API route, and Polly access in Mumbai. |
| Pause future daily jobs | Update the features stack with `ScheduleEnabled=false`. Already queued work can still run. To pause processing queued jobs as well, disable the worker's SQS event source mapping. The story bucket and DynamoDB table have retain policies. |

The optional stack adds usage for Polly characters, Scheduler and SQS requests, Lambda duration, DynamoDB reads and writes, S3 storage and requests, SES sends, and CloudWatch logs. Groq usage remains on the existing account. Polly requests synthesize live on a cache miss, so estimate cost from uncached characters. [AWS Pricing Calculator](https://calculator.aws/)
