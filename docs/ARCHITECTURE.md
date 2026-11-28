# TeamOS Architecture

## 1. Architecture overview

TeamOS uses the confirmed React and Python stack with MySQL as its relational system of record. The initial shape is a modular application: a React single-page frontend communicates with a FastAPI backend, which owns authentication, authorization, business rules, persistence, real-time access, and AI orchestration.

```text
Employee browser
  React + TypeScript + Vite + Tailwind CSS + shadcn/ui
        | HTTPS / JSON API             | authenticated WebSocket
        +-------------------------------+
                        FastAPI backend
      identity/access | collaboration modules | real-time | AI/RAG
                         | SQLAlchemy
                         v
                       MySQL
                         ^
             authorized retrieval/index adapter
                         |
               LangChain orchestration -> local Ollama
                         |
               persistent Chroma behind VectorStore
```

The diagram describes logical boundaries, not separate deployable services. Persistent Chroma is the local development vector adapter; the production vector provider and deployment topology remain open.

## 2. Frontend

- **React + TypeScript + Vite** provide the browser application and development/build tooling.
- **Tailwind CSS + shadcn/ui** provide styling primitives and reusable interface components.
- The frontend presents organization and resource context and calls backend APIs. It may hide controls the employee cannot use for clarity, but frontend state is never an authorization boundary.
- The API returns short-lived access JWTs in JSON; clients keep them in memory and send them as bearer tokens. The opaque refresh token is held only in a Secure, HttpOnly, SameSite cookie. Neither token is stored in localStorage/sessionStorage or sent in URLs. Cookie-authenticated refresh/logout requests require an Origin allowlist check and a CSRF token in a custom request header.
- WebSocket connections use the same short-lived JWT in a Secure, HttpOnly cookie scoped to `/api/v1/ws`; the JWT is also returned in login/refresh responses for in-memory HTTP bearer use. The backend validates exact `Origin`, current session/user status, organization membership, role permission, and resource membership. The UI must handle revocation and reconnect behavior without assuming an earlier authorization remains valid.

## 3. Backend

- **FastAPI** exposes versioned HTTP APIs and authenticated WebSocket endpoints.
- **SQLAlchemy** maps relational entities and supports transaction boundaries. **Alembic** owns schema evolution through reviewed migrations.
- Organize backend code by domain modules (identity/access, organizations, teams, projects, tasks, messaging, meetings, documents, and AI), with shared infrastructure for configuration, database sessions, authentication, authorization, and errors.
- Keep request handling thin: endpoints validate transport inputs and delegate to domain/service operations. Authorization and tenant scoping belong in backend service/query paths, not only in route guards.
- Use MySQL transactions and constraints to protect durable state. WebSocket delivery and AI orchestration must not become alternate paths around the same access policies.

### 3.1 Authentication and authorization

#### JWT and session lifecycle

- Passwords use Argon2id; plaintext passwords are never stored.
- Issue a signed JWT access token with a 15-minute expiry and an opaque, cryptographically random refresh token with a maximum 30-day absolute lifetime. Rotation does not extend that maximum lifetime. Only active users may log in.
- Return access JWTs in JSON and keep them in client memory for HTTP bearer authorization. Set the refresh token in a Secure, HttpOnly, SameSite cookie and the same short-lived access JWT in an HttpOnly cookie scoped only to the WebSocket endpoint. Refresh/logout require CSRF protection and exact Origin validation. Tokens must never appear in URL query parameters or browser localStorage/sessionStorage.
- The access JWT includes the subject, session ID (`sid`), issuer, audience, issued/expiry times, and key ID (`kid`). Validate signature using an explicit algorithm allowlist, issuer, audience, expiry, required claims, and known active/verification key ID on every HTTP request and WebSocket handshake.
- Store only a cryptographic hash of each high-entropy refresh token. On every successful refresh, atomically consume the presented token, record its hash as used, issue a new token, and replace the session's current hash. A previously consumed token presented again triggers reuse detection and revokes the entire session family.
- Store server-side session state with creation time, last refresh, fixed absolute expiry, and revocation status. Check session and user status on protected requests, including WebSocket messages/subscriptions, so explicit revocation takes effect before the access JWT expires.
- **JWT signing decision:** use HS256 for this single modular monolith, with a high-entropy secret of at least 32 bytes loaded only from environment/secret injection. `kid` selects the active signing key from a configured key ring; verification accepts the active key and retained previous keys. For rotation, add a new key, switch the active `kid`, retain the previous key for at least the 15-minute access-token lifetime plus clock skew, then remove it. All API instances must receive the same key ring, so production values belong in a managed secret store. Asymmetric signing is deferred until independent verification services are needed.
- **Refresh/CSRF storage:** each session row stores only SHA-256 hashes of its current opaque refresh token and synchronizer CSRF token. Refresh uses a MySQL row lock and transaction, records the consumed hash in token history, rotates both secrets, and never extends the fixed 30-day session expiry. Reuse of a historical refresh token revokes that session family.
- **Cookie/CSRF policy:** login and refresh return access JWTs in the response body and set the refresh cookie as HttpOnly. They also set the same short-lived JWT in an HttpOnly cookie scoped only to `/api/v1/ws` for the browser's WebSocket handshake. A separate readable CSRF cookie is paired with a matching custom header and checked against the session's stored CSRF hash. Refresh/logout require an exact configured Origin. Local HTTP development may disable Secure with SameSite=Lax; production requires Secure, with SameSite=Lax/Strict for same-site deployments or None only with HTTPS and CSRF/Origin checks.
- **Logout:** revoke the current session and clear the refresh, CSRF, and WebSocket access cookies. Other device sessions remain active unless the user chooses “log out all sessions.”
- **Expiration:** access-token expiry requires refresh; refresh fails after 30 days from session creation, after session revocation, or after user/membership deactivation. The user must authenticate again.
- **Revocation/deactivation:** logout, refresh-token reuse, account deactivation, or administrator revocation marks affected sessions revoked. Account deactivation revokes all user sessions. Organization membership suspension/removal invalidates the active organization context immediately; requests under another active membership may continue only if the user account and session remain valid.
- WebSocket authentication uses the secure cookie during the handshake and validates the `Origin` against the configured frontend origins. Never pass tokens in query parameters. Recheck session, membership, and resource permissions on subscription and protected message handling; close or de-authorize connections on revocation.

#### Permission precedence

For every operation, require an active user/session, active organization membership, and the organization's baseline permission. Teams and projects grant read access to active organization members when no resource-membership row exists; an existing row is an explicit decision, so a removed row or missing operation grant denies access. Writes and administrative operations always require an explicit resource operation grant as well as the organization baseline. Project-linked tasks inherit project read access by default; any task-membership row, including a removed row or a row without `tasks.read`, overrides inheritance. A resource grant cannot bypass organization membership or role restrictions. Team membership never implies access to private channels or documents.

Organization owners/admins can perform granted organization-management operations but do not automatically read private direct messages or private documents. Exceptional access to protected content requires an explicit exceptional-access permission, a resource-specific grant, a reason, and an audit event. It follows the same organization-membership and backend checks. The same policy function and current authorization state govern REST, WebSockets, and AI retrieval.

Scope repository queries and writes by organization; validate every related record's organization using composite constraints. Treat IDs and vector hits as references, not proof of access. Authorize before returning data, mutating it, emitting events, or hydrating AI content.

### 3.2 Tenant isolation

The initial design uses a shared MySQL schema with an `organization_id` on every tenant-owned record. Tenant-scoped unique keys and composite foreign keys enforce that relationships cannot cross organizations. Every resource membership references `organization_memberships`, never a bare user ID. Backend data access must require an organization scope, with isolation verified across every module.

This approach reduces operational cost and simplifies cross-module transactions compared with a database per tenant. Its trade-off is that correctness depends on consistent scoping in application queries and constraints; a missed filter can expose another tenant's data. The schema and access layer therefore need defense in depth. A database-per-tenant model can be reconsidered if regulatory or customer isolation requirements justify its migration, backup, and operational complexity.

## 4. Database

MySQL is the source of truth for organizations, memberships, roles, collaboration metadata, and authorization state. SQLAlchemy models and Alembic migrations define and evolve the relational schema. See [DATABASE_DESIGN.md](DATABASE_DESIGN.md) for entities, relationships, and tenant-safe constraints.

Transactions preserve relationships between organizations, users, memberships, roles, and owned resources. The table-level contract, including keys, defaults, nullability, indexes, and delete behavior, is in [DATABASE_DESIGN.md](DATABASE_DESIGN.md). Soft deletion/status changes make content inaccessible immediately; dependency-aware retention jobs perform later physical purge. Document content uses a storage protocol; development uses the ignored `backend/.local_storage/documents` directory. Production must configure `DOCUMENT_STORAGE_DIR` or replace the provider with approved object storage. Document content and vector data are not assumed to reside in MySQL.

Document uploads store generated-key original bytes in the same private local storage root, while extracted text remains in the existing content-version storage. MySQL keeps the original filename, detected extension/MIME type, byte count, storage key, and ingestion status. PDF extraction uses `pypdf`; DOCX extraction uses `python-docx` on an in-memory file without filesystem extraction. The 10 MiB default upload limit is configured by `DOCUMENT_MAX_UPLOAD_BYTES` (maximum 100 MiB). The additive `b3a81d5e90c2` migration adds nullable metadata for compatibility with existing text-only documents; it must be applied before using multipart upload/download.

## 5. Real-time

FastAPI WebSockets provide real-time collaboration. The backend authenticates with the WebSocket-path-scoped access cookie during handshake, validates `Origin`, binds the connection to an organization/resource context, authorizes each action, and filters each outbound event using current recipient access. Revocation invalidates subscriptions and stops delivery. A MySQL transactional outbox fans committed events to each API instance's local socket registry. Each instance polls for events it has not acknowledged, so delayed commits do not depend on a time overlap or auto-increment order. Persisted message history is the recovery path for reconnecting clients.

## 6. AI and RAG

- A backend AI module orchestrates retrieval/generation with **LangChain** and **Ollama**. Initial indexed sources are documents and meeting notes; messages and other sources are future extensions.
- Each chunk carries organization ID, source type, source ID, content version, ACL version, and permission metadata. Metadata is a filtering hint, never the authoritative ACL.
- Use a pluggable vector-storage adapter. Persistent Chroma and Ollama embeddings are the initial local development choices; production provider and model sizing remain open. Authorized source indexing currently runs synchronously through explicit document/meeting-note routes. Relational chunk metadata and permission-gated hydration remain authoritative.
- For each query, resolve the employee's currently permitted sources from MySQL. Vector search may return candidate chunk IDs and scores; before fetching/hydrating content or sending it to Ollama, the backend checks current organization membership, baseline role permission, resource membership/grant, resource permission, source status, and matching content/ACL versions.
- Revocation, membership changes, source deletion, or ACL changes immediately make old chunks ineligible through live permission/version checks. Physical vector deletion may run asynchronously; stale index metadata never restores access. Content changes enqueue versioned re-indexing; old chunks remain excluded until current version is indexed and verified.
- Treat retrieved content as untrusted input. Prompt injection cannot grant access or override system policy; the initial RAG path does not expose tools that can mutate data.
- REST, WebSocket delivery, and AI retrieval use the same backend authorization rules.

The trade-off is additional live permission filtering and index consistency work; it preserves access revocation even when an external vector index is stale.

### Organization discovery and join requests

Organizations receive a unique `TM-` public code with 60 random bits. Public lookup returns only the organization name and code; the code is the shareable discovery handle, while existing UUID-scoped APIs remain internal tenant routing keys. Code lookup and join submission use the shared MySQL HMAC-keyed rate ledger with configurable IP and per-user limits. A database unique constraint is authoritative for code uniqueness.

Join requests are a separate lifecycle from invitations. Requests never create a membership until approval; only `organization.members.manage` reviewers (currently Owner/Admin) can list or decide them. Approval locks the tenant/request state, verifies the applicant is not active already, and calls the same membership activation helper used by invitation acceptance. Approval assigns Employee, audits the change, and uses existing membership-scoped notifications. The database's generated pending-user key prevents duplicate pending requests while preserving terminal history. `allow_join_requests` defaults true; turning it off blocks new submissions without changing pending rows.

The UI shows account email as stored. Email verification is not implemented, so it does not label addresses verified. Existing notifications require an organization membership: reviewers are notified on submission and applicants after approval; rejected applicants see their own status through the authenticated status endpoint because they do not yet have a notification recipient membership.

## 7. Trust boundaries and request flow

1. The browser sends an authenticated request or opens an authenticated WebSocket.
2. FastAPI validates identity and resolves active organization membership.
3. The domain operation checks the required permission and scopes all resource lookups and writes to that organization.
4. SQLAlchemy persists or reads tenant-safe relational data; constraints reinforce valid relationships.
5. For AI requests, the backend retrieves only currently authorized sources, then calls the configured LangChain/Ollama path.
6. For real-time updates, the backend sends only events authorized for each connected recipient.

The browser, user-supplied IDs, document contents, model output, and vector search results are untrusted. The backend and its current authorization state are authoritative.

## 8. Architecture Decisions

- **Application shape:** modular React frontend and FastAPI backend, initially one product deployment; domain boundaries remain explicit.
- **Tenant model:** shared MySQL schema with organization-scoped rows, composite tenant-aware foreign keys, and backend scoping.
- **Authorization:** layered role baseline AND resource membership/grant AND resource permission. Deny wins; grants cannot bypass active organization membership or organization role restrictions. Parent inheritance is opt-in. Organization administrators do not implicitly read private DMs or documents; exceptions are explicit and audited.
- **Authentication:** Argon2id, 15-minute JWT access tokens, opaque refresh tokens with a 30-day absolute family lifetime, rotation/reuse detection, hashed server-side refresh sessions, secure HttpOnly SameSite cookies, CSRF and Origin checks, session revocation, and key-ID-based key rotation.
- **Authentication throttling:** MySQL-backed, HMAC-keyed attempt ledger shared by API instances. Sorted row locks serialize login attempts across the email/IP and IP safety keys through Argon2 verification and outcome recording; registration attempts use an IP ledger. Failed login outcomes alone count, successful login resets prior failures under the same locks, expired rows are pruned, and storage errors fail closed. Forwarded IPs are trusted only from explicitly configured proxy peers.
- **Registration enumeration:** duplicate email remains HTTP 409 for development. A uniform response and verified-email activation are deferred production requirements.
- **Organization discovery:** shareable random organization codes are the public identifier; organization UUIDs remain tenant routing IDs. A MySQL generated pending-user key enforces one open request per applicant/organization while retaining approved, rejected, and cancelled history. Owner/Admin management uses existing `organization.update` and `organization.members.manage` permissions; invitations and join requests share membership activation logic.
- **Join-request notifications:** use the existing recipient-membership notification table. Applicants can receive approval after membership creation; rejection status is read from their own-request endpoint because notification rows cannot target users without organization membership. Verified email activation remains future work.
- **Organization role baseline:** organization-scoped built-ins are Owner, Admin, Manager, and Employee. Owner has all baseline organization permissions. Admin can perform routine membership and collaboration administration but cannot close the organization or transfer ownership. Manager receives collaboration management baseline permissions; Employee receives ordinary read/use permissions only. Resource assignments and permission checks remain mandatory after baseline RBAC; no role grants private DM/document read by itself. Custom role editing is deferred.
- **Invitation delivery:** invitation tokens are random and stored only as SHA-256 hashes, expire after seven days, and are consumed under a row lock. Local development returns the invite token directly in the response for manual inspection. Production invitation creation fails closed until an email provider is configured; raw tokens are never logged.
- **Real-time:** secure-cookie WebSocket handshake with Origin validation and current authorization checks for subscriptions, actions, and outbound events. Message and outbox rows commit together in MySQL; each API instance polls the shared outbox and fans events to its authorized local sockets. Reconnect recovery uses persisted message history.
- **RAG:** initial sources are documents and meeting notes; messages are excluded. LangChain uses Ollama for local chat and embeddings. Persistent Chroma is the local vector adapter, with collection versioning by embedding model. MySQL chunk metadata and current authorization/version checks remain authoritative.
- **RAG indexing:** authorized employees explicitly request indexing. Source text is split into versioned chunks, embeddings are upserted, and relational rows become query-eligible only after indexing and a fresh permission/version check succeed. Failed or superseded chunks remain ineligible; vector cleanup is best effort.
- **RAG retrieval:** derive permitted source IDs in MySQL before vector search; Chroma filters by organization/source IDs and returns candidate chunk IDs/scores only. Recheck current account, membership, role baseline, resource grants/participant access, source state, and content/ACL versions before hydrating text and sending it to Ollama. Revocation and version mismatch exclude stale vectors immediately.
- **Local AI configuration:** `OLLAMA_BASE_URL`, `OLLAMA_CHAT_MODEL`, `OLLAMA_EMBEDDING_MODEL`, and `CHROMA_PERSIST_DIRECTORY` select local providers/storage. Defaults are `llama3.2:3b` for chat and `embeddinggemma` for embeddings; Ollama/model weights must be available locally. No paid API is used.
- **Outbox operations:** polling uses a 250 ms interval and bounded batches, with durable per-instance acknowledgements rather than a cursor, so delayed commits remain discoverable regardless of age or ID ordering. A 15-minute consumer lease distinguishes live API instances; each heartbeats every five seconds. A stale consumer's pending rows are preserved until a live replacement acknowledges them. Duplicate message IDs are suppressed per live socket. Seven-day retention cleanup removes only expired events acknowledged by all registered consumers; persisted messages remain the reconnect path. Polling adds MySQL reads and delivery latency; no broker is required.
- **Deletion:** status/soft deletion immediately removes access; explicit retention jobs perform hard deletion and external blob/vector cleanup.

## 9. Remaining open questions

- The exact built-in role-to-permission seed matrix and whether custom organization roles will be supported.
- Copilot conversation history is not yet persisted; the current frontend chat is transient per organization/browser view.
- The final exceptional-access approval workflow and detailed resource permission catalog.
- The concrete managed secret provider for production JWT signing keys; HS256, key IDs, and overlap-based rotation are specified above.
- Production vector provider and Ollama deployment/model sizing; local Chroma requires durable single-host storage and is not selected as the production service.
- Production document/object storage provider, invitation delivery, hosting topology, outbox retention cleanup scheduling, observability, backups, and recovery objectives.
- Retention durations for sessions, audit events, deleted sources, and AI operational metadata.
- Production load testing and operational alerting for database-backed authentication throttling; provision the independent `AUTH_RATE_LIMIT_HASH_KEY` from the deployment secret manager.

