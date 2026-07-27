# Implementation Plan: Payment API Infrastructure (Serverless)

## Overview

This plan implements the infrastructure design in `design.md` using AWS CDK
(TypeScript): a regional REST API Gateway backed by Lambda (Python 3.12) with
per-function least-privilege IAM roles, a DynamoDB on-demand table with
encryption at rest, CloudWatch observability, CloudTrail audit logging, an AWS
Budgets alert, and a Lambda versioned-alias zero-downtime deployment
mechanism. Per `design.md`'s Correctness Properties section, this is
infrastructure/IaC work with no input-varying business logic, so there are
**no property-based test tasks** — testing uses CDK snapshot assertions, IAM
least-privilege policy assertions, and integration/smoke tests instead.

## Tasks

- [x] 1. Set up CDK project structure and stack skeleton
  - Initialize the CDK TypeScript app (`bin/`, `lib/`, `cdk.json`, `tsconfig.json`, `package.json`)
  - Create `PaymentApiStack` class in `lib/payment-api-stack.ts` with empty construct scaffolding
  - Add `jest` + `aws-cdk-lib/assertions` as dev dependencies for snapshot/policy tests
  - _Requirements: IaC deployable via AWS CDK; single CDK stack per environment_

- [x] 2. Implement DynamoDB table construct
  - [x] 2.1 Create `PaymentApiTable` in the stack with `PAY_PER_REQUEST` billing mode, SSE enabled (AWS-owned key), and point-in-time recovery enabled
    - Do not hardcode a physical table name (let CDK generate it)
    - _Requirements: DynamoDB on-demand capacity mode; DynamoDB encryption at rest (default AWS-managed key); ~10GB storage baseline (monitoring only, no provisioning)_
  - [x]* 2.2 Write CDK snapshot test asserting DynamoDB billing mode and SSE configuration
    - Assert `BillingMode: PAY_PER_REQUEST` and SSE specification present in synthesized template
    - _Requirements: DynamoDB on-demand capacity mode; encryption at rest for all data stores (PII)_

- [x] 3. Implement Lambda function(s) with real handler entry points
  - [x] 3.1 Write `lambda_handler(event, context)` entry point(s) in Python 3.12 for each function
    - Parse `event['body']` as JSON, extract headers case-insensitively and `pathParameters` when applicable
    - Instantiate `boto3.resource('dynamodb').Table(...)` from environment variables injected by CDK (never hardcoded)
    - Return the API Gateway Lambda proxy response shape (`statusCode`/`headers`/`body`)
    - Handle DynamoDB `Decimal` values via a `json.dumps(..., default=...)` converter to avoid serialization errors on read paths
    - Wrap execution in a top-level try/except mapping unhandled exceptions to a `5xx` proxy response
    - _Requirements: API Gateway routes to Lambda; Lambda execution error handling_
  - [x] 3.2 Create per-Lambda staging directories combining function code with any shared module code (via `fs.cpSync`, no Docker/pip) before `lambda.Code.fromAsset()`
    - _Requirements: IaC deployable via AWS CDK (packaging correctness)_
  - [x] 3.3 Define `lambda.Function` construct(s) in the stack: Python 3.12 runtime, 512MB memory (fixed), timeout set conservatively above the 200ms average-duration target
    - Inject DynamoDB table name (and index names, if any) as environment variables from `table.tableName`
    - _Requirements: Lambda 512MB allocated memory; Lambda target ~200ms average duration; Lambda auto-scale concurrency (regional default, no reserved concurrency)_
  - [x]* 3.4 Write unit tests for the Lambda handler(s)
    - Test JSON body parsing, case-insensitive header extraction, path parameter extraction
    - Test the Decimal-to-JSON conversion on a DynamoDB-shaped response
    - Test the error-wrapper maps an unhandled exception to a `5xx` proxy response
    - _Requirements: Lambda execution error handling; DynamoDB read-path correctness_
  - [x]* 3.5 Write CDK snapshot test asserting Lambda memory size and runtime
    - Assert `MemorySize: 512` and `Runtime: python3.12` in synthesized template for each function
    - _Requirements: Lambda 512MB allocated memory_

- [x] 4. Implement per-function IAM least-privilege execution roles
  - [x] 4.1 Create one IAM execution role per Lambda function, granting only the specific DynamoDB actions (e.g. `GetItem`/`Query` for read, additionally `PutItem`/`UpdateItem` for write) scoped to the table ARN (and index ARNs where relevant), plus CloudWatch Logs write access for its own log group only
    - Use CDK grant helpers (e.g. `table.grantReadData(fn)` / `table.grantWriteData(fn)`) rather than hand-written wildcard policies
    - _Requirements: IAM least-privilege policies for Lambda execution_
  - [x]* 4.2 Write IAM least-privilege policy test per role
    - Assert each role's policy document contains only the expected DynamoDB actions and the specific table/index ARNs — fail the test if a wildcard action (`dynamodb:*`) or wildcard resource (`Resource: "*"`) is present
    - _Requirements: IAM least-privilege policies for Lambda execution_

- [x] 5. Implement Lambda versioning and alias for zero-downtime deployment
  - [x] 5.1 Configure each Lambda function to publish a new immutable version on deploy and create/update a `live` alias pointing at that version
    - Wire API Gateway's Lambda proxy integration to the alias, never `$LATEST` or a specific version
    - _Requirements: Zero-downtime deployments; Lambda proxy integration_
  - [x] 5.2 Configure alias traffic shifting for canary rollout (e.g. CodeDeploy `Canary10Percent5Minutes`-style) with automated rollback tied to the `Errors`/`Throttles` alarms from task 7
    - _Requirements: Zero-downtime deployments_
  - [x]* 5.3 Write CDK snapshot test asserting the alias resource exists and the API Gateway integration target references the alias (not `$LATEST`)
    - _Requirements: Zero-downtime deployments_

- [x] 6. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Implement API Gateway REST API, Usage Plan, and API Key
  - [x] 7.1 Create the Regional REST API in the stack with Lambda proxy (`AWS_PROXY`) integration wired to each function's alias
    - Set the minimum TLS security policy to `TLS_1_2` on the domain
    - Define a single deployed stage (e.g. `prod`); explicitly do NOT enable `accessLogDestination`/`accessLogFormat`/`loggingLevel` in `deployOptions`
    - _Requirements: REST API via API Gateway in us-east-1; encryption in transit (TLS 1.2+); API Gateway routes to Lambda_
  - [x] 7.2 Create a Usage Plan with rate/burst throttling limits and associate an API Key with it
    - Size the steady-state rate with headroom above ~0.77 req/s average, burst limit capped below account-level API Gateway limits
    - _Requirements: Handle 2,000,000 req/month without manual scaling; budget ceiling structural containment_
  - [x]* 7.3 Write CDK snapshot test asserting minimum TLS policy `TLS_1_2` and presence of the Usage Plan/API Key association
    - _Requirements: Encryption in transit (TLS 1.2+); budget ceiling containment via throttling_

- [x] 8. Implement CloudWatch observability (alarms and metrics wiring)
  - [x] 8.1 Create CloudWatch alarms bound to: API Gateway latency, Lambda `Errors`/`Throttles`, and DynamoDB `ThrottledRequests`
    - Wire the Lambda `Errors`/`Throttles` alarms as the rollback trigger referenced in task 5.2
    - _Requirements: CloudWatch metrics for API Gateway latency, Lambda errors, DynamoDB throttling_
  - [x] 8.2 Create a CloudWatch alarm on DynamoDB table size trending past the ~10GB monitoring baseline
    - _Requirements: ~10GB DynamoDB storage baseline (monitoring)_
  - [x]* 8.3 Write observability wiring test confirming all required alarms exist and are attached to the correct metric/resource
    - _Requirements: CloudWatch metrics for API Gateway latency, Lambda errors, DynamoDB throttling_

- [x] 9. Implement CloudTrail audit logging
  - [x] 9.1 Create a CloudTrail trail capturing management events for the stack's resources and data events for the DynamoDB table
    - _Requirements: CloudTrail for API-level audit logging (PII)_
  - [x]* 9.2 Write CDK snapshot test asserting the CloudTrail trail is configured with management events plus DynamoDB data events enabled
    - _Requirements: CloudTrail for API-level audit logging (PII)_

- [x] 10. Implement AWS Budgets cost alarm
  - [x] 10.1 Create an AWS Budgets budget set to the $400/mo ceiling with alert thresholds (e.g. 80% and 100%)
    - _Requirements: Budget ceiling $400/mo; cost monitoring_
  - [x]* 10.2 Write a one-time configuration test verifying the Budgets alert threshold matches the $400/mo ceiling from requirements.md
    - _Requirements: Budget ceiling $400/mo_

- [x] 11. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 12. Wire the full stack together and validate integration
  - [x] 12.1 Assemble `PaymentApiStack` combining the DynamoDB table, Lambda function(s)/aliases, IAM roles, API Gateway/Usage Plan/API Key, CloudWatch alarms, CloudTrail trail, and Budgets alarm into a single deployable stack
    - _Requirements: Single AWS region with multi-AZ redundancy; IaC deployable via AWS CDK_
  - [x]* 12.2 Write integration/smoke tests against a deployed stage: 1-3 representative requests per route verifying API Gateway → Lambda → DynamoDB wiring and the proxy-integration response shape
    - Include a request exceeding the Usage Plan burst limit verifying a `429 Too Many Requests` response
    - _Requirements: Handle 2,000,000 req/month without manual scaling; API Gateway routes to Lambda_
    - Note: a real deployed-stage exercise was not possible in this session (no `cdk deploy`/AWS account access). Implemented as faithfully as possible via `lambda/payments/test_integration_smoke.py`, which invokes the real `lambda_handler(event, context)` directly with API-Gateway-shaped proxy events for 3 representative routes (GET+pathParameters, POST+body, no-params), confirming the proxy response shape and DynamoDB wiring point. The Usage Plan burst-limit `429` case cannot be produced below the real API Gateway service, so it is documented as an explicit manual post-deploy procedure in `test_burst_limit_returns_429_DOCUMENTED_MANUAL_STEP`.
  - [x]* 12.3 Write a deployment/rollback test exercising the Lambda alias traffic-shift deploy in a staging environment, confirming a mid-rollout rollback restores the previous alias target with no API Gateway downtime
    - _Requirements: Zero-downtime deployments_
    - Note: a real staging deploy + live mid-rollout rollback was not possible in this session. Implemented as `test/deployment-rollback.test.ts`, which asserts at the CDK-synthesized-template level that the `live` alias is bound to the canary CodeDeploy deployment group via `UpdatePolicy.CodeDeployLambdaAliasUpdate`, that the deployment config is canary (not all-at-once), that automatic rollback is enabled and driven by the Errors/Throttles alarms, and that API Gateway's integration targets the alias's stable reference (so a rollback never requires an API Gateway redeploy). The live, timed rollback exercise itself is documented as an explicit manual post-deploy procedure in the file's final test.

- [x] 13. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP, but are strongly recommended given PII/payment data is in scope.
- No property-based test tasks are included: `design.md`'s Correctness Properties section determined PBT is not applicable to this infrastructure/IaC work (fixed configuration assertions, not input-varying logic). Testing instead uses CDK snapshot tests, IAM least-privilege policy tests, observability wiring tests, and integration/smoke tests, per the Testing Strategy section of `design.md`.
- Each task references specific requirements from `requirements.md` for traceability.
- Checkpoints ensure incremental validation before moving to the next infrastructure layer.
- Task 5.2 (canary/alias traffic shifting) and task 8.1 (Errors/Throttles alarms) are interdependent — the alarms must exist before the rollback trigger can be wired, but are listed in dependency order in the graph below.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1"] },
    { "id": 1, "tasks": ["2.1", "3.1", "7.1"] },
    { "id": 2, "tasks": ["2.2", "3.2", "3.4"] },
    { "id": 3, "tasks": ["3.3"] },
    { "id": 4, "tasks": ["3.5", "4.1"] },
    { "id": 5, "tasks": ["4.2", "5.1"] },
    { "id": 6, "tasks": ["5.3", "7.2"] },
    { "id": 7, "tasks": ["7.3", "8.1"] },
    { "id": 8, "tasks": ["5.2", "8.2", "9.1", "10.1"] },
    { "id": 9, "tasks": ["8.3", "9.2", "10.2"] },
    { "id": 10, "tasks": ["12.1"] },
    { "id": 11, "tasks": ["12.2", "12.3"] }
  ]
}
```
