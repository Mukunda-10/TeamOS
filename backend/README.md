# TeamOS Backend

FastAPI modular-monolith backend for TeamOS. Implemented domains include authentication/session management, MySQL-backed authentication throttling, organizations/RBAC/invitations, teams, projects/tasks, private messaging, meetings/notes, documents with explicit grants, and permission-checked local RAG. SQLAlchemy 2.0 and Alembic manage relational persistence. WebSocket message events use a MySQL transactional outbox for multi-instance fan-out. This backend is still under active development and is not production-ready.

## Prerequisites

- Python 3.11 or newer
- MySQL 8.0 for the real database health check

## Set up on Windows

Run commands from `D:\TeamOS\backend` in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with the local MySQL username/password and JWT key settings. Do not commit `.env`; it is ignored by the repository. `.env.example` contains no signing secret. Generate a local HS256 key with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put the generated value in `.env` as `JWT_SIGNING_KEYS={"local-dev-1":"<generated-value>"}` and set `JWT_ACTIVE_KEY_ID=local-dev-1`. Never use a fallback or a checked-in signing secret. Production keys must come from a managed secret store.

Ensure the MySQL server is running and the configured database exists. The backend does not create the database or business tables automatically.

## Run the API

```powershell
uvicorn app.main:app --reload
```

The API listens at `http://127.0.0.1:8000`. Swagger UI is at `http://127.0.0.1:8000/docs`; OpenAPI JSON is at `http://127.0.0.1:8000/openapi.json`.

- `GET /api/v1/health` checks that the application is responding.
- `GET /api/v1/health/db` executes `SELECT 1` against the configured MySQL database and returns HTTP 503 with a generic message if the connection fails.

## Tests

```powershell
pytest
```

Tests use isolated SQLite data for unit coverage. They do not prove MySQL compatibility. A MySQL integration check can use unique test rows and remove only rows it created; never drop or reset `teamos_db`.

To run that opt-in integration check against the configured MySQL database:

```powershell
$env:TEAMOS_MYSQL_INTEGRATION = "1"
pytest -q tests\test_mysql_registration_integration.py tests\test_mysql_auth_integration.py
Remove-Item Env:TEAMOS_MYSQL_INTEGRATION
```

The integration tests use generated unique addresses, verify registration and the session lifecycle, then delete only their exact marked test rows and dependent sessions in `finally` blocks.

The database health API test uses a real in-memory SQLite `SELECT 1` via the same session dependency path. It does not validate MySQL connectivity. To test the configured MySQL connection locally, start the API and request:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/db
```

## Alembic

The Alembic environment imports the application's registered model metadata and uses the SQLAlchemy database URL. The user-table migration is additive and reviewed before application.

```powershell
alembic current
alembic revision --autogenerate -m "describe schema change"
alembic upgrade head
```

Review every generated migration before applying it. To inspect the current revision, run `alembic current`. Do not use destructive database reset commands.

## User registration

`POST /api/v1/auth/register` creates a global active user account. It does not create an organization or membership. Names are trimmed; emails are validated and compared using a trimmed, case-folded normalized value. Passwords must be 12–128 characters and are stored only as Argon2id hashes.

Request:

```json
{
  "full_name": "Alex Morgan",
  "email": "alex@example.com",
  "password": "a-long-example-password"
}
```

Success (`201 Created`):

```json
{
  "id": "7d75a098-5788-4c8f-9db5-4d9667edc409",
  "full_name": "Alex Morgan",
  "email": "alex@example.com",
  "status": "active",
  "created_at": "2026-11-09T12:00:00",
  "updated_at": "2026-11-09T12:00:00"
}
```

Duplicate email returns `409 Conflict` with `{"detail":"An account with this email already exists."}`. Invalid fields return `422` without echoing submitted values. Unexpected persistence failures return `500` with `{"detail":"Unable to register user."}`; SQL or driver details are not included.

The endpoint appears in Swagger at `http://127.0.0.1:8000/docs`.

## Login and sessions

- `POST /api/v1/auth/login` accepts `{"email":"alex@example.com","password":"..."}`. It returns a 15-minute access JWT, bearer token type, expiry seconds, and safe user profile. Invalid credentials and inactive accounts share a generic `401` response.
- `POST /api/v1/auth/refresh` rotates the opaque refresh token and CSRF token. It returns a new access JWT; the new refresh token is set only in an HttpOnly cookie.
- `POST /api/v1/auth/logout` revokes the current session and clears refresh/CSRF cookies.
- `GET /api/v1/auth/me` requires `Authorization: Bearer <access-token>` and returns the active user's safe profile.

Refresh tokens are random opaque values; MySQL stores only SHA-256 hashes. Sessions have a fixed 30-day expiry. Refresh runs in a row-locked transaction, records consumed hashes, and revokes the session family if a rotated token is reused. Access tokens include `sub`, `sid`, `iat`, `exp`, `jti`, `iss`, `aud`, and access-token type claims. The API validates signature, configured algorithm, key ID, issuer, audience, expiry, token type, account status, and live session revocation.

Refresh/logout require an exact `Origin` listed in `CORS_ORIGINS`, a readable CSRF cookie, and the same value in the configured `CSRF_HEADER_NAME` header. Browser clients must send cookies with credentials for these routes. Do not store access or refresh tokens in localStorage/sessionStorage; keep the short-lived access JWT in memory.

### Cookie and JWT environment settings

- `JWT_ALGORITHM`: HS256 only; unsupported algorithm values are rejected by configuration validation.
- `JWT_ACTIVE_KEY_ID` and `JWT_SIGNING_KEYS`: key ID and JSON map of key IDs to high-entropy secrets. Each key must meet the algorithm's minimum length (32 bytes for HS256). There is no built-in signing secret.
- `JWT_ISSUER`, `JWT_AUDIENCE`, `ACCESS_TOKEN_MINUTES` (maximum 15), and `REFRESH_TOKEN_DAYS` (maximum 30).
- `AUTH_COOKIE_SECURE`, `AUTH_COOKIE_SAMESITE`, `AUTH_COOKIE_DOMAIN`, and `AUTH_COOKIE_PATH` control cookies. Local HTTP uses `AUTH_COOKIE_SECURE=false` and `SameSite=Lax`; production must set Secure. Use Strict/Lax for same-site deployments. `SameSite=None` requires HTTPS/Secure and the same CSRF/Origin checks.
- `REFRESH_COOKIE_NAME`, `CSRF_COOKIE_NAME`, and `CSRF_HEADER_NAME` configure cookie/header names.

For key rotation, add a new key ID and secret to `JWT_SIGNING_KEYS`, switch `JWT_ACTIVE_KEY_ID`, and retain the previous key for at least the 15-minute access-token lifetime plus clock skew. Then remove the retired key. All API instances need the same key ring. Local development settings are not production settings.

### Authentication rate limits and trust proxy

Login and registration limits are stored in MySQL and shared by all API instances. Login permits five **failed** attempts per normalized-email/IP key and a configurable IP safety limit (default 30) in a fixed 15-minute window. Registration permits five attempts per IP in the same window. The ledger stores HMAC-SHA256 identifiers, not raw email addresses or IP addresses. Login holds sorted per-key row locks across password verification and records the outcome before releasing them; a successful login resets prior failures under those locks. Storage failures fail closed with HTTP 503; exceeded limits return HTTP 429 with `Retry-After`. Expired ledger rows are pruned during requests.

Configuration: `LOGIN_EMAIL_IP_LIMIT` (5), `LOGIN_IP_LIMIT` (30), `REGISTRATION_IP_LIMIT` (5), `AUTH_RATE_LIMIT_WINDOW_MINUTES` (15), `AUTH_RATE_LIMIT_HASH_KEY` (independent random secret, required in production), and `TRUSTED_PROXY_IPS` (comma-separated exact proxy addresses). In local development only, the JWT active signing key is used for keyed hashing when the separate hash key is unset. For deployments behind a proxy, list only trusted immediate peers and configure the proxy to replace/append `X-Forwarded-For` correctly; untrusted forwarded headers are ignored.

Registration intentionally returns HTTP 409 for a duplicate email during development, so it permits email enumeration. Rate limiting reduces automated probing but does not eliminate enumeration. A uniform response and verified-email activation workflow are production requirements; fake success responses are not used.

Login is serialized by its ledger keys while Argon2id verification runs. This prevents concurrent threshold bypass and makes successful-reset ordering explicit, at the cost of holding database row locks for the duration of password verification. Production capacity must be load-tested; tune Argon2 parameters and connection-pool sizing without weakening the lock invariant.

## Organizations and access control

- POST /api/v1/organizations creates an organization and its initial owner membership in one transaction, with built-in roles and permission mappings.
- GET /api/v1/organizations lists only the authenticated user's active organizations. GET/PATCH /api/v1/organizations/{organization_id} require active membership and the relevant baseline permission.
- GET /api/v1/organizations/{organization_id}/members lists tenant-scoped memberships. Membership status and role changes are guarded by organization RBAC; the current owner cannot be suspended/removed, and Owner role assignment uses the audited ownership-transfer endpoint.
- POST /api/v1/organizations/{organization_id}/transfer-ownership promotes an active member and demotes the former owner atomically. Final-owner protection is enforced by locking the organization row.
- POST/GET /api/v1/organizations/{organization_id}/invitations, resend, and revoke routes require invitation/member permissions. POST /api/v1/organizations/invitations/accept requires the authenticated account email to match the invitation. Invitations expire after seven days and store token hashes only.
- Each organization has a generated public code (`TM-` plus 12 cryptographically random base-32 characters, 60 bits of entropy). Lookup returns only organization name and code; the code, not the database UUID, is the shareable identifier. Authenticated members can view the code through organization settings; the existing `organization.update` permission (Owner/Admin) gates join-request settings and code regeneration.
- `GET /api/v1/organizations/lookup/{organization_code}` discovers an active organization. `POST /api/v1/organizations/join-requests` submits by code, and `POST /api/v1/organizations/{organization_id}/join-requests` is available for already-scoped clients. Both routes are authenticated, rate-limited, enforce the `allow_join_requests` setting, reject active members and duplicate pending requests, and never create membership before approval.
- Review routes use `organization.members.manage`, currently assigned to Owner/Admin. Approval locks the organization and request, rechecks membership, uses the same membership creation helper as invitation acceptance, assigns the built-in Employee role, and writes audit/notification rows atomically. Rejected/cancelled requests may be resubmitted as new request records; the database permits only one pending request per user and organization.
- Rate limits use the shared MySQL HMAC-keyed attempt ledger and fixed 15-minute window: organization code lookup defaults to 60 requests/IP, join submissions to 10/IP and 3/user. Configure with `ORGANIZATION_LOOKUP_IP_LIMIT`, `ORGANIZATION_JOIN_REQUEST_IP_LIMIT`, and `ORGANIZATION_JOIN_REQUEST_USER_LIMIT`. Storage failures fail closed; excessive requests return 429 with `Retry-After`.
- Existing organizations receive unique codes in the additive `3f9a71c2e6d4` Alembic migration. The migration also adds `allow_join_requests` (default true) and the join-request table. Turning requests off blocks new requests but leaves existing pending requests untouched.
- Request reviewers receive in-app notifications. Approved applicants receive one after membership creation. Rejected applicants cannot receive current in-app notifications because notifications require organization membership; their own-status endpoint is used instead. TeamOS has no email-verification state, so reviewer views return the stored account email without claiming it is verified. Verified-email activation is a future production requirement.
- Local development invitation responses include development_token; the dev provider logs/sends nothing. Production requests fail with 503 until a production email provider is configured. No raw invitation token is written to logs.

The initial built-in role matrix is documented in docs/ARCHITECTURE.md. Role permissions are an organization baseline only. Every resource module must additionally enforce resource membership and operation permissions; Owner/Admin roles do not grant private DM or private document access. Cross-organization FKs protect roles, memberships, invitations and owner assignment. Organization-supplied IDs never establish membership.

## Collaboration modules and security scope

- Teams, Projects, Tasks, Conversations, Meetings, Notes, Documents and their memberships/grants are organization-scoped and use composite tenant foreign keys.
- Project/task APIs live under `/api/v1/organizations/{organization_id}/...`; every request verifies current organization membership, baseline role permission and the resource audience grant.
- Private conversations are visible to active participants only; organization owners/admins do not receive implicit DM access. WebSocket messaging validates the exact Origin, a path-scoped HttpOnly access cookie, live session/user/membership state, and conversation membership before every send/delivery.
- WebSocket message persistence and outbox insertion commit atomically. Each API instance polls MySQL for events without its durable acknowledgement and delivers only after rechecking each local socket's current session and conversation membership. The poller uses a 250 ms interval, a 500-event batch, five-second heartbeats, and a 15-minute instance lease. Acknowledgements are idempotent; a stale consumer's unacknowledged rows are preserved until a live replacement acknowledges them. Duplicate durable message IDs are suppressed per live socket. Seven-day cleanup deletes expired events only after every registered consumer acknowledged them. Persisted message history is the reconnect path. Production load tuning remains operational work.
- Meetings require participant membership for read access. Meeting-note attendee access is off by default and must be enabled explicitly by the creator; note content and ACL versions advance on edits/shares.
- Document text is stored via a `DocumentContentStore` protocol. Development uses `backend/.local_storage/documents` (ignored by Git). Production must configure `DOCUMENT_STORAGE_DIR` or replace the provider. Content is immutable/versioned at the storage layer; database metadata swaps versions transactionally. Document owner grants are explicit; project inheritance is opt-in; direct/team/project grants are permission-scoped. Revocation increments ACL version and marks indexed chunks stale immediately.
- Initial RAG sources are documents and meeting notes; messages remain excluded. Authorized employees explicitly index a source into versioned chunks. LangChain orchestrates local Ollama chat (`OLLAMA_CHAT_MODEL`, default `llama3.2:3b`) and embeddings (`OLLAMA_EMBEDDING_MODEL`, default `embeddinggemma`); `OLLAMA_BASE_URL` defaults to `http://127.0.0.1:11434`. Ollama and model weights must already be available locally. No paid API is used.
- Persistent Chroma is the current local vector adapter at `CHROMA_PERSIST_DIRECTORY` (default `backend/.chroma_data`, ignored by Git). The adapter is replaceable through `VectorStore`; a production provider is not selected. MySQL chunk rows preserve source type/ID, organization, versions, permission metadata and indexing state. Retrieval resolves currently allowed source IDs before vector search, then rechecks membership, role baseline, grants/participant access, source state and content/ACL versions before loading source text. Chroma text is never inserted into the prompt directly. Revocation immediately excludes stale chunks; physical vector cleanup is best effort.
- Indexing routes are `POST /api/v1/organizations/{organization_id}/documents/{document_id}/index` and `POST /api/v1/organizations/{organization_id}/meetings/{meeting_id}/notes/index`. Query is `POST /api/v1/organizations/{organization_id}/ai/query`. Missing Ollama, Chroma or database services produce generic errors; provider details and private prompts/content are not logged.

The role/permission catalog is evolving; production custom-role management and exceptional-access workflows remain future work. WebSocket outbox polling and local RAG limitations are described above.

### Document uploads and Copilot frontend

`POST /api/v1/organizations/{organization_id}/documents/upload` accepts multipart PDF, DOCX and UTF-8 TXT files. The backend validates file signatures or container contents rather than trusting the client MIME type, generates a server-side filename, stores original bytes under a root-confined key, extracts text locally, and indexes it through the existing Ollama and Chroma adapters. Upload size defaults to 10 MiB; configure `DOCUMENT_MAX_UPLOAD_BYTES` (maximum 100 MiB). PDF extraction uses `pypdf`; DOCX extraction uses `python-docx` over an in-memory file without extracting archive paths to disk. Install the updated `requirements.txt` before starting the API.

The original file is available through `GET /api/v1/organizations/{organization_id}/documents/{document_id}/download`; extracted text remains available through the existing permission-checked content endpoint. The API reports `uploaded`, `processing`, `ready` and `failed` ingestion states. If Ollama or Chroma is unavailable, the original file and metadata remain stored with `failed` processing status and indexing can be retried through the existing `/index` route. Apply the additive document-upload metadata migration after reviewing it and taking the normal database backup.

The browser Copilot uses the existing `/api/v1/organizations/{organization_id}/ai/query` endpoint and returns backend source IDs. Chat history is currently temporary in browser memory; it is cleared on organization switching or by Clear chat. No paid or cloud AI service is used.
