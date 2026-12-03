# Inkling ✦

Inkling is a creative writing workspace. Give it a name, a theme and a mood to generate an original poem or short story. The hosted app uses Cognito sign-in and a Python Lambda that calls Groq.

[Open Inkling](https://d1fozl1svxxpkg.cloudfront.net/)

## Run locally

```sh
npm install
npm start
```

Open `http://localhost:3000` and choose **Continue as guest** to try the local mock writer. A signed-in account is required for live generation on the hosted site.

## AWS architecture

- S3 stores the frontend files and CloudFront serves them over HTTPS.
- Cognito manages user accounts. API Gateway verifies the Cognito access token before forwarding the generation request to Lambda.
- The optional daily story stack uses EventBridge Scheduler, SQS, DynamoDB and private S3 storage. It can email the story through SES. Amazon Polly provides neural narration through the same authenticated API.

See [Daily Story deployment and operations](docs/story-features.md) for setup, verification and recovery.
