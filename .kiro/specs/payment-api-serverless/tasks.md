# Implementation Plan: Payment API (Serverless)

## Overview

This plan builds the payment orchestration API incrementally: IaC scaffolding first, then
the shared payment-processor-client Lambda layer and data layer, then each Lambda handler
(CreatePayment → GetPayment → ListPayments → RefundPayment) with its correctness-property
tests placed immediately after its implementation, then API Gateway wiring (routes, request
validation models, API keys/usage plan), then IAM/observability hardening, then integration
and infrastructure smoke tests. Language: Python 3.12 (per design). IaC: AWS CDK (Python) —
chosen because the team has no container experience and the design is pure serverless;
CDK keeps infra and Lambda code in one language/toolchain. Property-based tests use
`hypothesis` with `max_examples=100`, mocking the payment processor and using a local/
in-memory DynamoDB (`moto`).

## Tasks

- [ ] 1. Set up project structure and shared interfaces
  - Create the CDK app skeleton (`app.py`, `cdk.json`, `requirements.txt`/`pyproject.toml`)
  - Create `src/payments/` package layout: `handlers/`, `layer/processor_client/`, `models.py`
  - Create `tests/` package with `unit/`, `property/`, `integration/`, `infrastructure/` subfolders
  - Add `hypothesis`, `moto`, `pytest`, `boto3`, `aws-cdk-lib` to dev/runtime dependencies
  - _Requirements: Operational (IaC deployability)_

- [ ] 2. Implement shared data models and validation
  - [ ] 2.1 Implement `Payment` dataclass and `PaymentStatus` enum matching the DynamoDB item schema (`paymentId`, `idempotencyKey`, `status`, `amountCents`, `currency`, `processorToken`, `processorChargeId`, `createdAt`, `updatedAt`, `failureReason`)
    - _Requirements: F.2, F.8_
  - [ ] 2.2 Implement input validation functions: `amountCents` positive-integer check, ISO 4217 currency code check, PAN-shaped token detection (13-19 digits + Luhn check)
    - _Requirements: F.3, F.4, F.11_
  - [ ]* 2.3 Write unit tests for validation functions
    - Test boundary cases: zero/negative/float `amountCents`, malformed currency codes, Luhn-valid vs Luhn-invalid digit strings, non-digit tokens
    - _Requirements: F.3, F.4, F.11_
  - [ ]* 2.4 Write property test for token integrity and PAN rejection
    - **Property 7: Token integrity and PAN rejection**
    - **Validates: Requirements F.11**

- [ ] 3. Implement the payment-processor-client Lambda layer
  - [ ] 3.1 Define `PaymentProcessorClient` Protocol and `ProcessorResult` dataclass in `src/payments/layer/processor_client/`
    - _Requirements: F.1, F.5_
  - [ ] 3.2 Implement a real HTTP-based processor client adapter (charge/refund, passing through idempotency keys to the processor)
    - _Requirements: F.1, F.7_
  - [ ] 3.3 Implement a fake/mock `PaymentProcessorClient` for tests (call counter, configurable outcome: succeeded/declined/timeout/error)
    - _Requirements: F.1, F.5, F.7, F.10_
  - [ ] 3.4 Package the client as a CDK Lambda Layer construct
    - _Requirements: Operational (IaC deployability)_

- [ ] 4. Define the DynamoDB table and GSIs in CDK
  - [ ] 4.1 Create the `Payments` table construct: `paymentId` partition key, on-demand billing mode, AWS-managed KMS encryption at rest
    - _Requirements: Data Layer (on-demand capacity, encryption at rest)_
  - [ ] 4.2 Add GSI `idempotency-index` (PK `idempotencyKey`) and GSI `status-createdAt-index` (PK `status`, SK `createdAt`)
    - _Requirements: F.1, F.8_
  - [ ]* 4.3 Write infrastructure smoke test asserting table billing mode, SSE configuration, and both GSI key schemas via CDK synth assertions
    - _Requirements: Data Layer (on-demand capacity, encryption at rest)_

- [ ] 5. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 6. Implement CreatePayment handler
  - [ ] 6.1 Implement request parsing/validation (reuse Task 2.2 validators) and the conditional-write idempotency pattern against DynamoDB (`ConditionExpression: attribute_not_exists`)
    - _Requirements: F.1, F.2, F.3, F.4, F.11_
  - [ ] 6.2 Implement the race-loser path: on `ConditionalCheckFailedException`, read back the existing record (via idempotency-index if needed) and return it instead of charging again
    - _Requirements: F.1_
  - [ ] 6.3 Implement the processor-call and terminal-status-update path (PENDING → SUCCEEDED|FAILED), including timeout/decline/error outcome mapping to `failureReason`
    - _Requirements: F.10_
  - [ ] 6.4 Implement the top-level error-handling wrapper (validation 400s, processor timeout 502, decline 402, unhandled exception 500) and the consistent JSON error envelope
    - _Requirements: F.3, F.4, F.11_
  - [ ]* 6.5 Write unit tests for CreatePayment handler
    - Test request parsing edge cases, error-envelope formatting, processor result → failureReason mapping
    - _Requirements: F.3, F.4, F.10_
  - [ ]* 6.6 Write property test for create-payment idempotency
    - **Property 1: Create-payment idempotency**
    - **Validates: Requirements F.1, F.2**
  - [ ]* 6.7 Write property test for invalid input producing no side effects
    - **Property 2: Invalid input produces no side effects**
    - **Validates: Requirements F.3, F.4**
  - [ ]* 6.8 Write property test for processor failure never leaving a payment stuck in PENDING
    - **Property 6: Processor failure never leaves a payment stuck in PENDING**
    - **Validates: Requirements F.10**

- [ ] 7. Implement GetPayment handler
  - [ ] 7.1 Implement single `GetItem` lookup by `paymentId` with read-only access pattern and 404 handling for nonexistent IDs
    - _Requirements: F.9 (error handling: not-found)_
  - [ ]* 7.2 Write unit tests for GetPayment handler
    - Test found/not-found paths and generic 404 body (no information leakage)
    - _Requirements: F.9_

- [ ] 8. Implement ListPayments handler
  - [ ] 8.1 Implement `Query` against `status-createdAt-index` with `status` filter and `createdAt` ascending ordering
    - _Requirements: F.8_
  - [ ] 8.2 Implement pagination (`limit` request param + `nextToken` encoding/decoding of DynamoDB `LastEvaluatedKey`)
    - _Requirements: F.8_
  - [ ]* 8.3 Write unit tests for ListPayments handler
    - Test GSI query parameter construction, pagination token round-trip, missing/invalid `status` filter
    - _Requirements: F.8_
  - [ ]* 8.4 Write property test for list filtering correctness
    - **Property 5: List filtering correctness**
    - **Validates: Requirements F.8**

- [ ] 9. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 10. Implement RefundPayment handler
  - [ ] 10.1 Implement payment lookup and refundability check (status must be `SUCCEEDED`, not already refunded), rejecting with 409 otherwise
    - _Requirements: F.5, F.6_
  - [ ] 10.2 Implement the idempotent refund-processor-call and status transition to `REFUNDED`, including idempotency-key replay handling (return existing refund result, no new processor call)
    - _Requirements: F.5, F.6, F.7_
  - [ ]* 10.3 Write unit tests for RefundPayment handler
    - Test rejection paths for each non-SUCCEEDED status, error-envelope formatting
    - _Requirements: F.5, F.6_
  - [ ]* 10.4 Write property test for refund reachable only from SUCCEEDED
    - **Property 3: Refund is reachable only from SUCCEEDED**
    - **Validates: Requirements F.5, F.6**
  - [ ]* 10.5 Write property test for refund idempotency
    - **Property 4: Refund idempotency**
    - **Validates: Requirements F.7**

- [ ] 11. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 12. Define API Gateway REST API, routes, and request validation models in CDK
  - [ ] 12.1 Create the regional REST API construct with TLS 1.2+ security policy enforced
    - _Requirements: API Layer (REST API exposure), Security (encryption in transit)_
  - [ ] 12.2 Define the 4 routes (`POST /payments`, `GET /payments/{paymentId}`, `GET /payments`, `POST /payments/{paymentId}/refund`) wired to their respective Lambda integrations
    - _Requirements: API Layer (routing to Lambda)_
  - [ ] 12.3 Define API Gateway request-validation models (required fields, types, enum values) for `POST /payments` and `POST /payments/{paymentId}/refund` matching the illustrative JSON schemas
    - _Requirements: F.3, F.4_
  - [ ]* 12.4 Write infrastructure smoke test asserting request-validation models are attached to the two POST routes via CDK synth assertions
    - _Requirements: F.3, F.4_

- [ ] 13. Configure API Gateway API key and usage plan
  - [ ] 13.1 Create an API Gateway API Key and Usage Plan with throttling/quota aligned to the 100,000 requests/month capacity plan, and associate it with the REST API stage
    - _Requirements: API Layer (100,000 req/month), Compute Layer (auto-scale concurrency)_
  - [ ]* 13.2 Write infrastructure smoke test asserting the usage plan quota/throttle values and API-key requirement on all 4 routes via CDK synth assertions
    - _Requirements: API Layer (100,000 req/month)_

- [ ] 14. Configure Lambda function settings and least-privilege IAM roles
  - [ ] 14.1 Set 512MB memory and appropriate timeout on all 4 Lambda functions in CDK
    - _Requirements: Compute Layer (512MB memory, 200ms target duration)_
  - [ ] 14.2 Define per-function least-privilege IAM roles: CreatePayment (table write + idempotency-index read), GetPayment (table read-only), ListPayments (status-createdAt-index read-only), RefundPayment (table read/write)
    - _Requirements: Security (least-privilege IAM)_
  - [ ]* 14.3 Write infrastructure smoke test with one assertion per execution role verifying it grants only the expected DynamoDB actions/resources
    - _Requirements: Security (least-privilege IAM)_

- [ ] 15. Wire CloudWatch metrics/alarms and CloudTrail audit logging in CDK
  - [ ] 15.1 Configure CloudWatch alarms for API Gateway latency, Lambda errors, and DynamoDB throttling using each service's emitted metrics
    - _Requirements: Monitoring (CloudWatch metrics)_
  - [ ] 15.2 Configure a CloudTrail trail capturing API Gateway management/data events for audit logging
    - _Requirements: Security (CloudTrail audit logging)_
  - [ ]* 15.3 Write infrastructure smoke test asserting CloudTrail trail existence and CloudWatch alarm wiring (metric namespace/dimensions) via CDK synth assertions
    - _Requirements: Monitoring (CloudWatch metrics), Security (CloudTrail audit logging)_

- [ ] 16. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 17. Wire handlers, layer, table, and API Gateway together in the CDK stack
  - [ ] 17.1 Assemble the full stack: attach the processor-client layer to all 4 functions, grant table/GSI IAM permissions, connect Lambda integrations to their routes, pass table name/GSI names via environment variables
    - _Requirements: API Layer, Compute Layer, Data Layer, Security_
  - [ ]* 17.2 Write an IaC plan/synth snapshot test for the full stack
    - _Requirements: Operational (IaC deployability)_
  - [ ]* 17.3 Write a one-time cost-estimate check asserting the stack's pay-per-use configuration (no provisioned/idle capacity) stays consistent with the $500/mo budget ceiling
    - _Requirements: Operational (budget ceiling)_

- [ ] 18. Write integration tests across all 4 routes
  - [ ]* 18.1 Write deployed-stage smoke tests for `POST /payments`, `GET /payments/{paymentId}`, `GET /payments`, and `POST /payments/{paymentId}/refund` (1-3 representative requests each) against a sandboxed/test-mode processor account, verifying status codes and end-to-end API Gateway → Lambda → DynamoDB wiring
    - _Requirements: F.1, F.5, F.8, F.9_

- [ ] 19. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP; core implementation tasks (unmarked) are never optional.
- Property tests (2.4, 6.6, 6.7, 6.8, 8.4, 10.4, 10.5) each validate exactly one of the 7 correctness properties from `design.md`, using `hypothesis` (`max_examples=100`), a mocked `PaymentProcessorClient`, and a local/in-memory DynamoDB (`moto`).
- Infrastructure/smoke tests (4.3, 12.4, 13.2, 14.3, 15.3, 17.2, 17.3) are deliberately NOT property-based — they check one-time configuration facts (billing mode, IAM policy documents, TLS policy, alarm wiring, cost estimate), per the design's Testing Strategy rationale.
- Checkpoints (5, 9, 11, 16, 19) give natural pause points: after the data layer, after read/write handler groups, and before/after final wiring.
- All Lambda code targets Python 3.12 per the design; IaC uses AWS CDK (Python) to keep one language across infra and application code.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1"] },
    { "id": 1, "tasks": ["2.1", "3.1", "4.1"] },
    { "id": 2, "tasks": ["2.2", "3.2", "3.3", "4.2"] },
    { "id": 3, "tasks": ["2.3", "2.4", "3.4", "4.3"] },
    { "id": 4, "tasks": ["6.1", "7.1", "8.1"] },
    { "id": 5, "tasks": ["6.2", "8.2"] },
    { "id": 6, "tasks": ["6.3"] },
    { "id": 7, "tasks": ["6.4"] },
    { "id": 8, "tasks": ["6.5", "6.6", "6.7", "6.8", "7.2", "8.3", "8.4"] },
    { "id": 9, "tasks": ["10.1"] },
    { "id": 10, "tasks": ["10.2"] },
    { "id": 11, "tasks": ["10.3", "10.4", "10.5"] },
    { "id": 12, "tasks": ["12.1"] },
    { "id": 13, "tasks": ["12.2", "13.1", "14.1"] },
    { "id": 14, "tasks": ["12.3", "14.2"] },
    { "id": 15, "tasks": ["12.4", "13.2", "14.3"] },
    { "id": 16, "tasks": ["15.1", "15.2"] },
    { "id": 17, "tasks": ["15.3"] },
    { "id": 18, "tasks": ["17.1"] },
    { "id": 19, "tasks": ["17.2", "17.3", "18.1"] }
  ]
}
```
