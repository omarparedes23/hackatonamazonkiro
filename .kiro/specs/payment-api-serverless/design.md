# Design Document: Payment API (Serverless)

## Overview

This design implements a payments REST API on the AWS Serverless pattern selected by the
Architecture Intelligence Agent (API Gateway + Lambda + DynamoDB, us-east-1). The
infrastructure requirements in `requirements.md` are treated as fixed constraints; this
document elaborates the **functional** design derived from the original user intent:

> "necesito una API de pagos con alta disponibilidad, presupuesto ajustado"
> (a payments API, high availability, tight budget)

### Key functional decisions

Since the handoff document defers functional elaboration to this spec, the following
decisions establish the scope of "a payments API":

1. **The system is a payment orchestration API, not a card processor.** It does not store,
   process, or transmit raw Primary Account Numbers (PANs). It integrates with a third-party
   PCI DSS Level 1 certified payment processor (e.g. Stripe, Adyon-style processor) via
   tokenization: the client obtains a single-use payment token from the processor's
   client-side SDK, and this API only ever receives/stores that token, never raw card data.
   This is a deliberate design choice to satisfy the "tight budget" constraint — building
   and maintaining a PCI DSS SAQ-D compliant cardholder data environment (CDE) is far more
   costly (network segmentation, quarterly ASV scans, annual audits) than operating within
   SAQ-A scope, where card data never touches our servers. This keeps the $0.82/mo
   infrastructure estimate realistic; a from-scratch CDE would invalidate that budget.
2. **Core resource: Payment.** A payment represents one attempt to move money from a payer
   to the merchant, referencing a processor token, an amount, a currency, and a status.
3. **Idempotency is a first-class functional requirement.** "Alta disponibilidad" (high
   availability) implies clients will retry on timeouts/5xx; without idempotency, retries
   risk duplicate charges. This is the single highest-risk functional gap in the
   infrastructure handoff, so it is elaborated fully below.
4. **No user/auth-management functionality is introduced.** The requirements handoff does
   not mention a user directory. API access is authenticated via API Gateway API keys /
   IAM auth (machine-to-machine, e.g. merchant backend calling this API), not end-customer
   login. This keeps scope aligned with the infra handoff's implied team size (3 devs, no
   container experience) and budget.

## Architecture

### High-level architecture

```mermaid
graph TB
    Client[Client / Merchant Backend]
    APIGW[API Gateway<br/>REST API, regional endpoint]
    Auth[API Gateway<br/>API Key + Usage Plan]
    L1[Lambda: CreatePayment]
    L2[Lambda: GetPayment]
    L3[Lambda: ListPayments]
    L4[Lambda: RefundPayment]
    DDB[(DynamoDB<br/>Payments Table<br/>on-demand)]
    Processor[Third-party Payment<br/>Processor API<br/>e.g. Stripe/Adyen]
    CW[CloudWatch<br/>Metrics + Alarms + Logs]
    CT[CloudTrail<br/>Audit Log]
    KMS[AWS KMS<br/>Encryption Keys]

    Client -->|HTTPS/TLS 1.2+| APIGW
    APIGW --> Auth
    APIGW --> L1
    APIGW --> L2
    APIGW --> L3
    APIGW --> L4
    L1 -->|charge token| Processor
    L4 -->|refund| Processor
    L1 --> DDB
    L2 --> DDB
    L3 --> DDB
    L4 --> DDB
    DDB -.encrypted with.-> KMS
    L1 -. emits .-> CW
    L2 -. emits .-> CW
    L3 -. emits .-> CW
    L4 -. emits .-> CW
    APIGW -. logs to .-> CT
```

### Request flow: Create Payment (happy path)

```mermaid
sequenceDiagram
    participant C as Client
    participant AG as API Gateway
    participant L as Lambda (CreatePayment)
    participant D as DynamoDB
    participant P as Payment Processor

    C->>AG: POST /payments {idempotency_key, token, amount, currency}
    AG->>L: invoke (validated request)
    L->>D: conditional put (idempotency_key as PK, ConditionExpression: attribute_not_exists)
    alt idempotency key already exists
        D-->>L: ConditionalCheckFailedException
        L->>D: get existing payment record
        L-->>AG: 200 OK (existing payment, no duplicate charge)
    else new key
        D-->>L: success (record status=PENDING)
        L->>P: charge(token, amount, currency)
        P-->>L: processor result (succeeded/failed)
        L->>D: update record status=SUCCEEDED|FAILED
        L-->>AG: 201 Created (payment resource)
    end
    AG-->>C: response
```

### Why this architecture fits the constraints

- **High availability**: API Gateway and Lambda are regional, multi-AZ by default with no
  configuration required. DynamoDB on-demand replicates synchronously across 3 AZs. No
  single-AZ dependency exists anywhere in the request path, satisfying the 99.9%
  availability target and the "multi-AZ redundancy" operational requirement without
  provisioning standby capacity (which would cost money while idle).
- **Tight budget**: Every component is pay-per-use (API Gateway per-request, Lambda
  per-invocation+duration, DynamoDB on-demand per-request-unit). There is no idle
  infrastructure cost, consistent with the $0.82/mo estimate. Avoiding a self-built CDE
  (see functional decision #1) is the single largest budget-protecting decision.
- **PII/payment data**: Only tokens, not PANs, are stored, which keeps DynamoDB encryption
  at rest + IAM least-privilege sufficient for the data we actually hold, rather than
  requiring PCI-grade key management infrastructure.

## Components and Interfaces

### API Gateway (REST API)

Regional REST API, TLS 1.2+ enforced via API Gateway security policy. Authenticated via
API Gateway API Keys tied to Usage Plans (per-client throttling and quota, doubling as a
crude cost-control backstop against runaway traffic exceeding the 100,000 req/month
capacity plan).

| Method | Path | Lambda | Purpose |
|---|---|---|---|
| POST | `/payments` | CreatePayment | Create/charge a new payment (idempotent) |
| GET | `/payments/{paymentId}` | GetPayment | Retrieve a single payment by ID |
| GET | `/payments` | ListPayments | List payments (paginated, filterable by status/date range) |
| POST | `/payments/{paymentId}/refund` | RefundPayment | Refund a previously succeeded payment (idempotent) |

Request validation (required fields, types, enum values) is enforced at the API Gateway
model-validation layer before invoking Lambda, to fail fast on malformed input without
consuming Lambda invocation cost.

### Lambda Functions

All functions: Python 3.12 runtime, 512MB memory (per infra requirement), target p50
duration 200ms. Each function has its own least-privilege execution role (see Security).

- **CreatePayment**: Validates input, performs the idempotent-write pattern against
  DynamoDB, calls the payment processor client, records the terminal status.
- **GetPayment**: Single `GetItem` by `paymentId`. Read-only IAM role.
- **ListPayments**: `Query` against a GSI (`status-createdAt-index`) with pagination
  (`limit` + `nextToken` backed by DynamoDB `LastEvaluatedKey`). Read-only IAM role.
- **RefundPayment**: Loads the payment, validates it is refundable (status == SUCCEEDED,
  not already refunded), calls the processor's refund API idempotently, updates status.

### Payment Processor Client (shared Lambda layer)

A shared Lambda layer wraps the third-party processor SDK/HTTP client. It is the only
component that communicates with the processor. Its interface (illustrative):

```python
class PaymentProcessorClient(Protocol):
    def charge(self, token: str, amount_cents: int, currency: str,
               idempotency_key: str) -> ProcessorResult: ...
    def refund(self, processor_charge_id: str,
               idempotency_key: str) -> ProcessorResult: ...

@dataclass(frozen=True)
class ProcessorResult:
    succeeded: bool
    processor_charge_id: str
    failure_reason: str | None
```

The processor's own idempotency-key support (most PCI-certified processors, e.g. Stripe,
support this natively) is passed through, providing defense-in-depth alongside our
DynamoDB-level idempotency check.

## Data Models

### DynamoDB table: `Payments`

Single-table design, on-demand capacity mode, encryption at rest via AWS-managed KMS key
(per infra requirement).

| Attribute | Type | Notes |
|---|---|---|
| `paymentId` (PK) | String (UUIDv4) | Partition key |
| `idempotencyKey` | String | Client-supplied key; unique per logical payment attempt |
| `status` | String | `PENDING` \| `SUCCEEDED` \| `FAILED` \| `REFUNDED` |
| `amountCents` | Number | Amount in minor currency units (avoids float rounding) |
| `currency` | String | ISO 4217 code, e.g. `USD` |
| `processorToken` | String | Single-use tokenized reference from processor (never a raw PAN) |
| `processorChargeId` | String \| null | Set once processor confirms the charge |
| `createdAt` | String (ISO 8601) | |
| `updatedAt` | String (ISO 8601) | |
| `failureReason` | String \| null | Populated when `status = FAILED` |

**Global Secondary Index — `idempotency-index`**: PK = `idempotencyKey`. Used to detect
duplicate submissions even if the caller does not know the resulting `paymentId` yet (e.g.
first request timed out client-side before the response arrived, but the write succeeded
server-side).

**Global Secondary Index — `status-createdAt-index`**: PK = `status`, SK = `createdAt`.
Supports `ListPayments` filtering/sorting without a table scan.

### Request/response schemas (illustrative, for API Gateway models)

```json
// POST /payments request
{
  "idempotencyKey": "string (required, 1-128 chars)",
  "processorToken": "string (required)",
  "amountCents": "integer (required, > 0)",
  "currency": "string (required, ISO 4217, 3 chars)"
}

// Payment resource (response)
{
  "paymentId": "uuid",
  "status": "PENDING|SUCCEEDED|FAILED|REFUNDED",
  "amountCents": "integer",
  "currency": "string",
  "createdAt": "ISO-8601 string",
  "updatedAt": "ISO-8601 string",
  "failureReason": "string|null"
}
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

The properties below target the payment business logic implemented in the Lambda handlers
(request validation, idempotency handling, and state transitions). They deliberately
exclude infrastructure wiring and AWS-managed behavior (API Gateway routing, DynamoDB
replication, IAM enforcement, CloudTrail/CloudWatch delivery) — those are configuration
facts verified once via infrastructure/smoke tests, not universal properties over an input
space (see Testing Strategy).

### Property 1: Create-payment idempotency

*For any* valid `CreatePayment` request, submitting it one or more times with the same
`idempotencyKey` SHALL result in exactly one call to the payment processor's charge API,
and every response returned across all submissions SHALL describe the same payment
resource (identical `paymentId`, `status`, `amountCents`, `currency`).

**Validates: Requirements F.1, F.2** (derived from infra requirement: "alta disponibilidad"
implies client retries must not cause duplicate charges)

### Property 2: Invalid input produces no side effects

*For any* `CreatePayment` request where `amountCents` is not a positive integer, or
`currency` is not a valid 3-letter ISO 4217 code, the system SHALL reject the request
(4xx response) and SHALL NOT create a DynamoDB payment record or call the payment
processor.

**Validates: Requirements F.3, F.4**

### Property 3: Refund is reachable only from SUCCEEDED

*For any* payment record, requesting a refund SHALL call the processor's refund API and
transition the record's status to `REFUNDED` if and only if the record's current status
is `SUCCEEDED`; for any other status (`PENDING`, `FAILED`, `REFUNDED`), the refund request
SHALL be rejected and the processor's refund API SHALL NOT be called.

**Validates: Requirements F.5, F.6**

### Property 4: Refund idempotency

*For any* `SUCCEEDED` payment and any `RefundPayment` request, submitting the refund one
or more times with the same `idempotencyKey` SHALL result in exactly one call to the
processor's refund API.

**Validates: Requirements F.7**

### Property 5: List filtering correctness

*For any* set of stored payment records and any `status` filter value, the result of
`ListPayments` filtered by that status SHALL contain exactly the subset of records whose
`status` matches the filter, and SHALL be ordered by `createdAt` ascending.

**Validates: Requirements F.8**

### Property 6: Processor failure never leaves a payment stuck in PENDING

*For any* valid `CreatePayment` request and any processor outcome (success, decline,
timeout, or error), the payment record's final stored status SHALL be either `SUCCEEDED`
or `FAILED` — never left as `PENDING` — and when `FAILED`, `failureReason` SHALL be
populated.

**Validates: Requirements F.10**

### Property 7: Token integrity and PAN rejection

*For any* `processorToken` value submitted in a `CreatePayment` request, if the value
matches a PAN-shaped pattern (a 13-19 digit sequence passing the Luhn check), the request
SHALL be rejected; otherwise, the stored `processorToken` SHALL be byte-for-byte identical
to the value received.

**Validates: Requirements F.11**

## Error Handling

| Scenario | HTTP Status | Handling |
|---|---|---|
| Missing/malformed required field | 400 | Rejected at API Gateway request-validation model before Lambda invocation where possible; Lambda re-validates defensively |
| `amountCents` <= 0 or non-integer | 400 | Rejected in Lambda validation layer before any DynamoDB write |
| Invalid `currency` code | 400 | Rejected in Lambda validation layer before any DynamoDB write |
| `processorToken` is PAN-shaped | 400 | Rejected in Lambda validation layer; logged as a security-relevant validation event (no PAN value logged) |
| Duplicate `idempotencyKey` (in-flight or completed) | 200 | Returns the existing payment resource; no new processor call |
| Refund requested on non-`SUCCEEDED` payment | 409 | Rejected with a message indicating current status |
| Refund idempotency key replay | 200 | Returns the existing refund result; no new processor call |
| `GetPayment` for nonexistent `paymentId` | 404 | Generic not-found body; no information about other records leaked |
| Payment processor timeout | — (internal) | Treated as a failure outcome: record transitions to `FAILED` with `failureReason="processor_timeout"`; response is 502 to the client so it can decide whether to retry using the same `idempotencyKey` |
| Payment processor explicit decline | — (internal) | Record transitions to `FAILED` with `failureReason` from the processor's decline code; response is 402 Payment Required |
| DynamoDB conditional-write race (two concurrent requests, same new key) | — (internal) | Loser of the race reads back the winner's record and returns it, per Property 1 |
| Unhandled Lambda exception | 500 | Caught by a top-level handler wrapper; logged with request context (no sensitive data); generic error body returned to client |

All error responses use a consistent JSON envelope (`{"error": {"code": "...", "message": "..."}}`)
and never include the raw processor token, PAN-shaped input, or internal stack traces.

## Testing Strategy

### Unit and integration tests

- **Unit tests** (per Lambda handler): request parsing/validation edge cases, error-envelope
  formatting, mapping of processor result codes to `failureReason` values, GSI query
  parameter construction for `ListPayments`.
- **Integration tests**: deployed-stage smoke tests hitting each of the 4 routes with 1-3
  representative requests each, verifying correct status codes and end-to-end wiring
  (API Gateway → Lambda → DynamoDB, using a sandboxed/test-mode processor account).
- **Infrastructure/smoke tests** (not property-based — see rationale below): DynamoDB table
  billing mode and SSE configuration, Lambda memory/timeout configuration, IAM policy
  document least-privilege checks (one assertion per execution role), API Gateway TLS
  policy, CloudTrail trail existence, CloudWatch alarm wiring, IaC plan/synth snapshot,
  and a one-time cost estimate check against the $500/mo budget ceiling.

### Property-based tests

PBT is appropriate for the payment business logic (Properties 1-7 above) because that
logic is testable as pure/mockable functions with a large, meaningfully-varying input
space (amounts, currencies, tokens, status sequences, processor outcomes) where retry and
edge-case bugs are exactly the kind of defect PBT excels at finding — this is a payments
system, so duplicate-charge and stuck-pending bugs are high-severity. PBT is explicitly
**not** used for the infrastructure-configuration requirements (API Gateway/DynamoDB/IAM/
CloudTrail/CloudWatch setup) enumerated in `requirements.md`, since those are one-time
configuration facts that don't vary with input — see the Infrastructure/smoke tests above.

- **Library**: `hypothesis` (Python), matching the Lambda runtime (Python 3.12).
- **Minimum 100 iterations** per property test (Hypothesis default `max_examples=100`,
  explicitly set rather than relying on the library default).
- The payment processor is **mocked** in all property tests (a fake `PaymentProcessorClient`
  implementing the `Protocol` from Components and Interfaces, with a call counter and
  configurable outcome) — no real network calls, keeping iteration cost near-zero and
  avoiding sandbox-account rate limits.
- DynamoDB is exercised via a local/in-memory implementation (e.g. `moto` or DynamoDB Local)
  within property tests to keep iterations fast while still exercising the real
  conditional-write/query logic.
- Each test is tagged with a comment referencing its design property, e.g.:
  `# Feature: payment-api-serverless, Property 1: create-payment idempotency`
- Each of the 7 correctness properties is implemented as a **single** property-based test
  function (one test per property, not one per acceptance criterion it merges).

| Property | Test file (proposed) |
|---|---|
| 1. Create-payment idempotency | `test_create_payment_property.py` |
| 2. Invalid input produces no side effects | `test_create_payment_validation_property.py` |
| 3. Refund reachable only from SUCCEEDED | `test_refund_state_machine_property.py` |
| 4. Refund idempotency | `test_refund_idempotency_property.py` |
| 5. List filtering correctness | `test_list_payments_property.py` |
| 6. Processor failure never leaves PENDING | `test_create_payment_failure_property.py` |
| 7. Token integrity and PAN rejection | `test_token_validation_property.py` |
