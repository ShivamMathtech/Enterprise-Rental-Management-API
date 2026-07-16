# Security Guide

This repository is an enterprise engineering starter, not a compliance certification.

## Implemented controls

- Argon2 password hashing
- Short-lived JWT access tokens
- Rotating refresh-token families
- Refresh-token reuse detection and family revocation
- Account lockout after repeated login failures
- Role-based and branch-scoped authorization
- Request correlation IDs
- Security response headers
- Audit logging for privileged and financial actions
- Idempotent payment requests
- Soft operational states instead of destructive deletion
- Validation of booking conflicts, licenses, deposits and lifecycle transitions

## Required production hardening

1. Generate high-entropy secrets using a secret manager.
2. Terminate TLS at a trusted reverse proxy or load balancer.
3. Use PostgreSQL with encrypted storage, restricted network access and backups.
4. Encrypt identity documents, license numbers and other personal data at the field or application layer.
5. Replace mock payment completion with signed provider webhooks and provider-side idempotency.
6. Store media in private object storage; scan uploads and use short-lived signed URLs.
7. Apply IP/user/device-aware rate limits through Redis or an API gateway.
8. Add MFA for privileged staff.
9. Export logs to tamper-resistant centralized storage.
10. Define retention, privacy, insurance and rental-contract policies for the jurisdictions in which the service operates.

## Payment data

Do not send or store card PAN, CVV or full bank credentials through this API. Store only payment-provider references and safe metadata.

## Vulnerability reporting

Report vulnerabilities privately to `security@mathtech.example.com`. Do not include real customer data in reports.
