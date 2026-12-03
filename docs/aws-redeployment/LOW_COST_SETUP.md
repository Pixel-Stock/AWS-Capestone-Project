# Low-cost Inkling setup

This guide supersedes the EC2/ALB/NAT cost proposal. Those resources are optional and are not needed to run this application. The Groq local generator is implemented; the authenticated serverless application and infrastructure described below still need implementation. Do not publish the existing unauthenticated local server to the internet.

## 1. Protect the Groq key

The key supplied in chat should be treated as exposed. Revoke it in the Groq console and create a replacement. Never commit it to Git, put it in browser JavaScript, paste it into a public issue, or include it in a command that will be recorded. Configure spending/rate limits in Groq where available. The key must remain on the server.

## 2. Try real generation locally

1. Stop the existing mock server yourself if it is running on port 3000. It returns canned writing and does not call Groq.
2. In PowerShell, enter your replacement key as a process environment variable. Use `$env:GROQ_API_KEY = Read-Host 'Groq API key' -MaskInput`; do not paste the key into a file.
3. From the project folder run `python groq_server.py`.
4. Visit `http://localhost:3000/`. Try funny, mysterious and whimsical with identical other settings. Groq generates new text; selected moods are passed as explicit instructions. AI output is probabilistic, so style cannot be guaranteed on every request.
5. The server listens only on localhost. Closing its terminal stops it. `python -B -m unittest discover -s tests -v` runs the offline checks.

The login page is a preview only. It does not currently complete OAuth, create users, protect generation, or save history. The original `npm start` runs the mock server, not Groq.

## 3. Target AWS architecture

Static HTML/JS in private S3 → CloudFront; Cognito for verified accounts; API Gateway HTTP API with a Cognito JWT authorizer → Lambda API; SQS and Lambda worker for generation; DynamoDB for private jobs and history; CloudWatch for logs and alarms. Lambda reaches Groq over the internet without a VPC or NAT gateway. Use IAM roles for AWS permissions. Use a server-side secret store for the Groq key and account for its charges; never expose it to the frontend.

CloudFront, API Gateway, Lambda, SQS, Cognito, DynamoDB, logging, secret storage, and Groq may have usage fees or free allowances. Eligibility, credits and prices depend on the account, region and current service plans. Check the [AWS Pricing Calculator](https://calculator.aws/) and [Groq pricing](https://groq.com/pricing/) before enabling paid features. Budget alerts are delayed, not a hard spending cap. Avoid claiming a guaranteed zero bill.

## 4. Implementation and deployment sequence

These are next implementation steps; no stack has been created yet.

1. Check AWS account plan, payment status, region, remaining credits, and an affordable monthly ceiling in Billing. Configure budget notifications and MFA.
2. Implement and test a Cognito user pool, public client and hosted login using authorization code flow with PKCE, exact callback URLs, verification and password reset. Complete the browser callback and token lifecycle; validate JWTs at API Gateway.
3. Implement Lambda API routes, user-scoped DynamoDB keys and explicit authorization; users must not be able to read other users' records. Store passwords only in Cognito.
4. Implement transactional job admission and an outbox, SQS worker, idempotent completion, failure handling and a dead-letter queue. Set limits and test duplicate delivery and outage recovery before exposing generation publicly.
5. Package `backend/groq_generation.py` and validation in Lambda; retrieve the replacement API key from the chosen secret store using a least-privilege execution role. Do not store it in SAM templates, frontend files or logs.
6. Create a SAM/CloudFormation template for the API, Cognito, DynamoDB, SQS, Lambda, IAM and alarms. Deploy only after reviewing estimated costs and parameters. Configure S3 private access and CloudFront origin access control; forward authenticated API requests without caching.
7. Wire the frontend to the actual API and job statuses, preserve login through secure authentication flow, add history and deletion, and test with two accounts. Verify no secrets are returned to browsers or logs.
8. Test all moods with controlled live calls, plus throttling, token expiry, queue failure, duplicate delivery, recovery, mobile layout, and cost controls. Then upload static assets and use the CloudFront hostname.
9. Stop generation and remove unused services when finished; account for retained S3, DynamoDB, logs, secret, and queue resources.

Optional services such as Polly, WAF and Route 53 should wait until their purpose and cost are clear. SQS is useful for background retries and smoothing bursts; it does not eliminate direct database reads. A single synchronous API + Lambda is cheaper and simpler initially if asynchronous jobs are not needed, but it does not satisfy the previously proposed queue/recovery requirements.

References: [Groq API](https://console.groq.com/docs/api-reference), [Cognito JWT authorizer](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html), [Lambda pricing](https://aws.amazon.com/lambda/pricing/), [AWS Free account plans](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html).
