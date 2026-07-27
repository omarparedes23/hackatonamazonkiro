---
inclusion: always
---

# Lambda + CDK Deployment Lessons (learned in production, 2026-07-25)

These are not suggestions — they are real bugs that already happened during a
production deploy debugging session. Avoid them from the first attempt next
time CDK + Python Lambdas are generated.

## 1. Real handler required — never point directly at a domain function

Never point the `handler:` of a `lambda.Function` in CDK directly at a
domain/business function that requires named arguments (tables, providers,
etc.). Every Lambda needs a real `lambda_handler(event, context)` entry point
that:

- Parses `event['body']` as JSON
- Extracts headers case-insensitively
- Extracts `pathParameters` when applicable
- Instantiates real AWS resources (e.g. `boto3.resource('dynamodb').Table(...)`)
  from the environment variables already injected by the stack
- Calls the domain function with those dependencies
- Returns the API Gateway Lambda proxy response format:
  `{"statusCode": ..., "headers": ..., "body": json.dumps(...)}`

Wiring `handler` straight to a domain function (e.g. `create_payment(table, event)`)
breaks at invocation time because Lambda calls `handler(event, context)` --
positional/named arguments the domain function expects will not be there.

## 2. Shared module packaging — fromAsset() does not merge directories

If there's a Python module shared between Lambdas (e.g. `services/shared/`),
`lambda.Code.fromAsset()` pointed at a single directory does NOT automatically
include it. Without Docker or pip (avoid both unless there are real third-party
dependencies), build a per-Lambda staging directory that combines its own code
+ the shared module using Node's `fs.cpSync` before calling `fromAsset()`, the
same way it was implemented in `api-stack.ts` (`buildLambdaStagingDir`).

Do not assume `fromAsset()` will walk up to a shared parent directory or resolve
Python-style relative imports across separate asset roots -- it won't.

## 3. DynamoDB Decimal breaks json.dumps()

boto3 always deserializes DynamoDB numbers as `Decimal` on read, never as
int/float, regardless of how they were written. `json.dumps()` does not
serialize `Decimal` by default and will raise `TypeError: Object of type
Decimal is not JSON serializable`.

Any `lambda_handler` that reads data back from DynamoDB and returns it as an
HTTP response needs a `default=` argument in `json.dumps()` that converts
`Decimal` to `int` (when it has no decimal part) or `float` (when it does).

```python
def _decimal_default(obj):
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

json.dumps(response_data, default=_decimal_default)
```

This bug is easy to miss because the "happy path" (fresh data that never
round-tripped through DynamoDB) does not trigger it -- it only appears on
replay/read paths, which is exactly the kind of path that's undertested.

## 4. API Gateway access logging requires account-level setup first

Do not enable `accessLogDestination` / `accessLogFormat` / `loggingLevel` in a
Stage's `deployOptions` unless the account already has the CloudWatch Logs
role configured at the account level. It fails with:

```
CloudWatch Logs role ARN must be set in account settings to enable logging
```

For an MVP, skip it entirely rather than trying to configure the account-level
role as part of the stack.
