# code-review-security

## Purpose
Perform code review and security checks on agent-produced code before integration. Use when reviewing pull requests, merged agent output, or before declaring a task complete.

## When to use
- Reviewing code from any specialist agent before integration.
- Checking for hardcoded secrets, credentials, or API keys.
- Validating input sanitization and error handling.
- Detecting security vulnerabilities and regressions.

## Recommended implementation patterns
- Review checklist: correct API contract, input validation via Pydantic, parameterized queries, no secrets, consistent error shape, tests present.
- Secrets scan: search for `sk-`, `pk-`, `postgres://`, `mongodb://`, API key patterns, hardcoded passwords in all source.
- Dependency review: check for known-vulnerable packages; pin versions.
- Input validation: all endpoints validate via Pydantic; SQL uses parameterized queries; file uploads validated by type/size.
- Error handling: no stack traces leaked to clients; generic error shape used.
- Document findings in a review note; assign fixes via the orchestrator, not directly.

## Project conventions
- QA reviewer owns code review; read-only on source unless orchestrator delegates a fix.
- Review comments reference file paths and line numbers.
- Security findings flagged as critical/high/medium/low.
- All critical/high findings must be resolved before integration is declared complete.

## Common failure modes
- Reviewer modifies source directly instead of delegating; violates read-only rule.
- Missing review of integration seams (backend<->RAG, backend<->DB).
- Secrets in `.env.example` or comments that look real; treat all key-like strings as suspicious.
- Overlooking frontend XSS via unsanitized rendered content.

## Verification requirements
- Review performed for all code changed in a task before integration.
- Secrets scan returns clean on all source files.
- Critical/high security findings resolved or formally accepted by orchestrator.
- Review summary shared with orchestrator (files reviewed, findings, status).

## Security considerations
- Reviewer itself must not introduce secrets while reviewing.
- Do not copy credentials from reviewed code into notes or chat.
- Treat all findings as confidential until resolved; do not disclose in public channels.
