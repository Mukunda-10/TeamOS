# TeamOS Phase 2 Progress

This checkpoint records verified implementation only. The master Phase 2 backend remains incomplete; do not begin frontend integration.

## Milestone A — Authentication security hardening

**Status: implemented and verified.**

- Preserved registration, login, refresh, logout, `/me`, JWT session checks, CSRF, Origin validation, refresh rotation, and replay revocation.
- Fixed JWT configuration to HS256 only; existing key IDs and overlap-based key rotation remain supported.
- Added a MySQL-backed `auth_rate_limit_counters` ledger. Login keys use HMAC-SHA256 of normalized email plus canonical client IP, and an independent IP safety key. Raw identifiers are not stored.
- Login locks both ledger rows in deterministic keyed order through password verification and outcome recording. Failed attempts increment; successful login resets under the same locks. The limiter uses a separate DB session so session creation does not release those locks.
- Registration attempt counters use atomic MySQL upsert plus row locking. Exceeded limits return 429 with `Retry-After`; storage errors fail closed. Old rows are pruned through an indexed expiry field.
- Forwarded client addresses are honored only when the immediate peer appears in `TRUSTED_PROXY_IPS`; otherwise the peer address is used.
- Duplicate registration remains 409 for development and the email-enumeration trade-off is documented.

**Migration:** `c12a4e8f96d1` added `auth_rate_limit_counters` and `ix_auth_rate_limit_expiry`; prior revisions were not modified. Applied to configured MySQL; Alembic current was verified after this migration. `alembic check` reported no drift at that milestone.

**Concurrency and operational behavior:** Login holds both sorted ledger row locks from admission through Argon2 verification and outcome write, using a separate session from authentication persistence. Registration uses an atomic upsert followed by a row lock and bounded retries for MySQL deadlock/lock-timeout codes. Successful authentication resets only the serialized key rows; it cannot erase an in-flight outcome. Expiry is fixed-window UTC with indexed pruning. Forwarded IP input is trusted only from configured peer addresses. Rate-limit database errors fail closed.

**Tests:** Full backend suite: 27 passed, 6 opt-in MySQL tests skipped, one upstream Starlette/AnyIO deprecation warning. Opt-in real MySQL suite: 5 passed, covering parallel login failures, parallel registration attempts, concurrent success/reset and failure ordering, HTTP 429 across two independent FastAPI instances, and fail-closed storage errors. Python compilation, `pip check`, and frontend production build passed. Alembic head is `c12a4e8f96d1`; `alembic check` reports no drift. Existing registration and session lifecycle integration tests also passed in the combined MySQL run.

## Milestone B/C/D — Organizations, RBAC, and invitations

**Status: initial scope implemented and verified; collaboration resource modules remain.**

- Added tenant-scoped organizations, roles, memberships, role permissions, invitations, audit events, and an owner composite FK.
- Added atomic organization creation: provisional row, stable global permission catalog upsert, built-in role seed, owner membership, owner pointer, active status, and audit record commit together.
- Added membership-scoped organization list/detail/update/deactivate, member listing/status/role endpoints, audited owner transfer, final-owner protections, and centralized deny-by-default permission checks.
- Added invitation create/list/resend/revoke/accept operations. Tokens are random and stored only as SHA-256 hashes; acceptance checks account email and expiry under a row lock. Local development exposes the token in the response without logging it. Production creation fails closed until a delivery provider is configured.
- MySQL integration covers owner creation, role baseline, employee denial, outsider denial, cross-organization role FK rejection, invitation acceptance/expiry, final owner/transfer rules, concurrent invite creation, and concurrent acceptance.

**Migration:** `4c009a3f9b75` adds organization and authorization tables and the owner FK after membership creation. Applied to configured MySQL; drift was verified at that milestone. The attempted follow-up index migration was not applied because MySQL requires the FK-support index; the model now explicitly matches the existing generated index.

**Verification:** Full backend suite at that milestone: 27 passed, 8 opt-in MySQL tests skipped. Combined opt-in MySQL suite: 8 passed, including organization creation through the API, cross-org foreign-key rejection, invitation expiry, concurrent invitation create/accept, final-owner checks, and employee authorization denial. Python compilation and pip check passed. Frontend production build passed with no frontend source changes. Subsequent Teams migration: `ddd383c75dc0`.

## Milestone E — Teams

**Status: implemented and MySQL integration verified.**

- Added tenant-scoped team and team-membership models with composite organization FKs, unique member associations, and a composite FK requiring an assigned team lead to be a member of that team.
- Added team create/list/search/detail/update/archive, member list/add/remove, and lead assignment APIs. Every route requires active organization membership and centralized role permission; member writes also require an active user account.
- Team members may read teams under their org baseline, but cannot create/manage them; team membership itself grants no private channel or document access.
- Added a live MySQL integration test covering API authorization, concurrent duplicate-add idempotence, team lead assignment, cross-org FK rejection, and archival.

**Migration:** `ddd383c75dc0` adds `teams`, `team_memberships`, indexes, lead constraint, and the `teams.read` baseline permission. It was applied and the Teams MySQL integration passed (1 passed). No existing migration was edited.

## Milestone F — Projects and tasks

**Status: initial APIs implemented and verified against live MySQL.**

- Added tenant-scoped Projects/ProjectMemberships and Tasks/TaskMemberships models, request/response schemas, services, and organization-scoped CRUD APIs.
- Project creation atomically grants its creator project membership. Project list/detail require both organization-level `projects.read` and active project membership; project grants do not bypass role permission.
- Task creation checks project/team tenant ownership, requires project membership for project-linked tasks and active team membership for team-linked tasks, validates active same-organization assignees, and grants explicit task membership to creator and assignee.
- Task list/detail requires `tasks.read` plus explicit task membership or opt-in inheritance from a project membership. Project membership does not read tasks by default. Employees cannot mutate tasks without the management baseline permission.
- Project and task status/priority are constrained; task updates are audited; task deletion is soft deletion. Composite FKs prevent cross-organization project/team/creator/assignee references.
- Added additive migration `2cc6928ab2dc` creating Projects, ProjectMemberships, Tasks, TaskMemberships and backfilling project/task read permissions for existing organization roles. Applied without destructive DDL or user/session changes.
- InnoDB FK-supporting index names are represented in ORM metadata; `alembic check` now reports no drift.
- Live MySQL integration verified API creation and assignment, project-only visibility, explicit task assignment visibility, member denial, task completion, cross-org API denial, composite FK rejection, and concurrent project grants (1 passed). Full backend suite with all MySQL opt-in tests: 37 passed, one upstream AnyIO deprecation warning. `pip check` and Python compilation passed.

## Milestone G — Messaging, meetings, documents, and RAG access gate

**Status: implemented and live MySQL integration verified.**

- Added private channel/direct conversations, participant membership, persisted message send/history APIs, and creator-only participant management. Private conversations never grant access from organization-admin status alone.
- Added meeting scheduling, invite/accept/decline lifecycle, participant-scoped reads, and meeting notes that default to creator-only. Participants receive note access only when the creator explicitly enables inheritance; ACL/content versions increment on changes.
- Added document metadata/content/grant APIs. Development content uses an ignored local filesystem provider behind `DocumentContentStore`; production requires configured storage/provider. Immutable content keys and DB version swaps prevent partial replacement; archive/revocation immediately denies access and invalidates chunk metadata.
- Added direct, team and project document grants with operation permissions. Document reads require organization `documents.read` plus a current resource grant or explicit project inheritance; writes also require organization `documents.manage` and current `documents.write` resource permission. Admin roles do not bypass document grants.
- Added relational `rag_chunks` metadata for documents/meeting notes and a provider-neutral vector contract. RAG retrieval resolves current permitted source IDs, treats vector results as candidate IDs, rechecks live source membership and content/ACL versions, then hydrates content. Messages remain outside initial RAG scope.
- Added migrations `67274c445853` (messaging/meetings) and `a9d8cd7cfb0d` (documents/RAG metadata/content version), applied additively. Alembic drift was verified clean.
- Live MySQL tests passed for private DM access, meeting participant and note ACLs, WebSocket send/auth, document grants/revocation, content versioning, project inheritance, stale-chunk exclusion, cross-tenant FK rejection, and RAG hydration authorization.

## Milestone H — Notifications, activity, and analytics

**Status: initial APIs implemented and live MySQL integration verified.**

- Added recipient-scoped notifications, read/unread listing and recipient-only mark-read behavior. Notifications carry resource references and small labels, never message bodies.
- Existing audit events back the activity feed, but each event is filtered by current resource membership before it is returned. Private conversation activity is visible only to participants; private document activity requires current document access.
- Added organization aggregate overview metrics. `analytics.read` is limited to Owner/Admin; responses contain counts and task status totals only, no private rows/content.
- Added migration `b5760919a52e` for notifications and existing-role permission backfill. Applied to live MySQL; Alembic drift is clean.
- Live MySQL integration passed recipient isolation, cross-recipient read denial, private activity filtering, and analytics role denial/owner access.

## Verification checkpoint — 2026-11-09

**Status: verification passed; master scope remains in progress.**

- Fixed MySQL integration-test teardown ordering in document, messaging/meeting, and project/task integration tests. Notifications are now deleted before organization memberships, respecting their restrictive composite foreign keys. No application behavior or live data was altered by this fix.
- Ran the complete backend suite with `TEAMOS_MYSQL_INTEGRATION=1`: **40 passed**, including live MySQL integration tests for auth/rate limiting, organization/RBAC/invitations, teams, projects/tasks, messaging/meetings/WebSockets, documents/RAG authorization, and notifications/analytics. One upstream Starlette/AnyIO deprecation warning remains.
- Verified Python compilation (`compileall`) and dependency consistency (`pip check`: no broken requirements).
- Verified the configured live MySQL database reports Alembic head `b5760919a52e`; `alembic check` reports no new upgrade operations. No migration was applied during this verification.
- Ran `npm run build`: TypeScript build and Vite production build passed. No frontend source was changed in this continuation.

**Remaining master work (not verified or complete):**

- Implement and test the table-backed resource operation permissions specified for team, project, and task memberships; confirm every read and write path enforces both organization baseline and resource operation permissions.
- Provide shared multi-instance WebSocket fan-out. Current broadcasts are process-local.
- Implement the embedding/vector-index lifecycle and an actual LangChain/Ollama RAG query flow. Current work defines permission-checked source retrieval and a pluggable vector interface only.
- Continue end-to-end lifecycle, failure, concurrency, and security review coverage, then run the complete master verification gate. Phase 2 must not be represented as complete until these items pass.

## Resource authorization checkpoint — 2026-11-09

**Status: implemented and verified against MySQL; other master items remain open.**

- Added the three schema-specified permission junction tables: `team_member_permissions`, `project_member_permissions`, and `task_member_permissions`. Their composite `(organization_id, membership_id)` foreign keys ensure each permission association belongs to the same tenant resource membership. Permission rows reference the shared permission catalog.
- Added migration `73557acaa8f8` after `b5760919a52e`. It creates only new tables/indexes, idempotently backfills least-privilege `read` grants for existing active resource members, grants `manage` only to existing resource creators/leads, and creates resource memberships for legacy active team creators. It does not delete or rewrite users, sessions, or prior migrations. Migration was reviewed and applied to configured MySQL.
- Organization role permissions and resource operation permissions are now checked independently. An effective operation requires both. Membership/permission updates may delegate only operations the acting resource member already holds; resource grants cannot exceed the organization role's baseline.
- Team, project, and task list/detail/update/member operations now enforce their resource permissions. Added task member permission grant/revoke endpoints and project member removal. Resource writes recheck operation permission after acquiring the resource row lock so concurrent permission changes serialize with the write.
- MySQL integration now exercises owner/admin/manager/employee behavior, unshared administrator denial, resource-level delegation denial, baseline-role non-bypass, task operation grants, immediate resource access revocation, cross-tenant access, and concurrent membership grant idempotence.
- Latest full suite with `TEAMOS_MYSQL_INTEGRATION=1`: **40 passed**, one upstream Starlette/AnyIO deprecation warning. Python compilation, `pip check`, Alembic current/check, and frontend production build all passed. Live schema head: `73557acaa8f8`; `alembic check` reports no drift.

**Still open:**

- WebSocket delivery remains in-process only. A shared delivery transport is required for multi-instance fan-out.
- AI has permission-checked RAG retrieval and a vector-store protocol, but no embedding/index implementation or working LangChain/Ollama query flow.
- Broader full-backend security/lifecycle audit coverage remains necessary before declaring the master scope complete.

## Resource, real-time, and RAG checkpoint — 2026-11-09

**Status: resource authorization and MySQL WebSocket fan-out implemented and MySQL-verified. RAG indexing/retrieval orchestration implemented and tested with local deterministic substitutes; live Ollama/model execution remains unverified. Master Phase 2 remains incomplete.**

- Completed the team/project/task resource-operation tables, layered role-baseline plus resource-member plus operation checks, bounded delegation, revoke behavior, and row-lock rechecks described above. Added MySQL coverage for Owner/Admin/Manager/Employee, cross-tenant access, and escalation attempts.
- Added `websocket_outbox_events` and migration `fd0bce83dde2` (after `73557acaa8f8`). Message and outbox insertions share one MySQL transaction. Each API instance polls shared MySQL and delivers only after rechecking current session and conversation membership. Local MySQL tests verify separate app instances, authorized fan-out, clean disconnect/reconnect, and REST-to-WebSocket delivery. The poller uses a 250 ms interval, 500-row batches, a ten-second overlap and seven-day expiry. Durable message history is the reconnect recovery mechanism.
- Implemented persistent Chroma behind the `VectorStore` interface and local Ollama embedding/chat adapters. Configuration: `OLLAMA_BASE_URL`, `OLLAMA_CHAT_MODEL`, `OLLAMA_EMBEDDING_MODEL`, and `CHROMA_PERSIST_DIRECTORY`. Default models are `llama3.2:1b` and `embeddinggemma`. Chroma collections are versioned by embedding model. Metadata includes organization/source IDs, source type, content/ACL versions and permission metadata; MySQL remains the authorization authority.
- Added explicit document and meeting-note indexing routes and a LangChain grounded query chain. Index rows become eligible only after vector writes and a fresh source/permission/version check. Query resolves permitted sources before candidate search and rechecks permissions, source state and versions before loading relational/file-store content. Chroma page text is not trusted for prompt hydration. Revocation/version changes immediately exclude stale chunks; messages are not indexed.
- Added local Chroma persistence/tenant-filter/upsert/delete tests, LangChain orchestration tests, and extended the live MySQL document integration to exercise real relational indexing state transitions and permission-checked hydration with a deterministic vector fake. The local Ollama endpoint was not available in this environment; no models were downloaded, so real Ollama embedding/chat calls remain untested.
- Corrected the analytics MySQL test fixture teardown to delete dependent outbox rows before messages. A generated fixture left by the first failing teardown was verified by exact test-only org name, UUID, and unique test email prefix, then removed; no other database rows were modified.
- Updated architecture/backend docs with outbox polling and local RAG choices. `DATABASE_DESIGN.md` now specifies the outbox table and initial Chroma metadata role. Added `test_rag_vector_store.py` and `test_ai_query.py`.

**Verification:** Full backend test suite with `TEAMOS_MYSQL_INTEGRATION=1`: **43 passed**, one upstream Starlette/AnyIO deprecation warning. This includes live MySQL test coverage. Python `compileall` passed; `pip check` reports no broken requirements; frontend `npm run build` passed without frontend source changes. Live MySQL Alembic current is `fd0bce83dde2 (head)` and `alembic check` reports no new operations. No migration was run during this checkpoint; the outbox migration was already applied. Ollama connectivity/model execution was not verified because local socket access to `127.0.0.1:11434` was denied by the environment.

**Remaining:**

- Run an Ollama-backed smoke/integration test with the selected chat and embedding models installed locally, including actual embedding dimensionality, index/query, and provider failure behavior.
- Define and operate bounded outbox retention cleanup; the schema exposes expiry but cleanup scheduling is not implemented. Load-test MySQL polling interval, event volume, and delivery latency. The ten-second overlap covers ordinary delayed commits, not arbitrarily long uncommitted transactions; persisted message history remains the reconnect recovery source.
- Continue the broader backend security/lifecycle audit and exercise remaining failure/concurrency paths before any claim of complete or production-ready status.

## Final verification review — 2026-11-09

**Status: not ready for frontend integration. The Ollama chat model was verified, but the configured embedding model is missing; the redesigned outbox and final migration state could not receive live-MySQL verification in this run.**

### Implemented

- Corrected the configured Ollama chat model default from the unavailable `llama3.2` tag to the locally installed `llama3.2:1b`; updated `.env.example`, backend README, and architecture defaults. This did not download model weights.
- Replaced WebSocket outbox high-water/ten-second-overlap polling with per-instance durable acknowledgements. Polling selects rows lacking that instance's acknowledgement, so a delayed commit remains discoverable regardless of age/ID order. Acknowledgements use `(consumer_id, event_id)` uniqueness, are idempotent, and are recorded only after dispatch attempts. Duplicate message IDs are suppressed per live socket.
- Added a 15-minute consumer lease and five-second heartbeat. Cleanup retains expired outbox rows until every registered consumer has acknowledged them; a stale consumer is retired only after a live replacement has processed all events that it left pending. Cleanup runs in bounded batches every five minutes. Durable message history remains the reconnect recovery path.
- Added additive migration `0f6a1d2c4b90` for `websocket_outbox_consumers` and `websocket_outbox_acknowledgements`, after `fd0bce83dde2`. `alembic upgrade head` returned success and reported applying this revision. The migration only creates tables/indexes and preserves existing messages/users/organizations.
- Fixed a document write/revoke race: document writes and archive now acquire the same document row lock used for grant changes, then recheck the current write grant before proceeding.
- Static review confirmed access JWTs validate HS256, issuer, audience, expiry, key ID and token type; protected requests check current session/account state. Refresh rotation hashes opaque tokens, row-locks sessions, stores consumed hashes, and revokes on reuse. Rate-limit identifiers use keyed hashes, MySQL upserts/row locks, bounded retries and fail-closed errors. Resource access requires organization baseline plus resource membership/permission. Document and meeting-note retrieval rechecks current ACL/version before hydrating content. Notifications are recipient-scoped; analytics is behind `analytics.read` and returns aggregates. Reviewed logger calls do not include token, password, prompt or source-content values.

### Tested

- The last complete live-MySQL suite before the acknowledgement redesign: **43 passed**, one upstream deprecation warning. It covered authentication, RBAC, tenant isolation, documents, notifications/analytics and the earlier outbox implementation.
- Focused MySQL outbox test after applying `0f6a1d2c4b90` but before the final stale-consumer cleanup refinement: **2 passed**, one upstream deprecation warning. It exercised the 11-second delayed transaction, replay before acknowledgement, duplicate acknowledgement, and cleanup blocking. The final cleanup refinement itself was not rerun against MySQL.
- Current local-only tests: **4 passed** (`test_websocket_outbox.py`, `test_ai_query.py`, `test_rag_vector_store.py`). Python `compileall`, `pip check`, and frontend `npm run build` passed. Frontend source was not modified.
- Ollama was reachable during local checks and listed `llama3.2:1b` (1.3 GB). A real LangChain/Ollama question-answering call returned the expected answer `BLUE-17` using that installed tag.
- Git inspection found no commit on branch `main` and no files in the current `HEAD` tree; workspace files show as untracked. `backend/.env` is matched by `.gitignore`. Therefore no workspace file or secret is committed; the current working tree itself has no tracked baseline to scan as a commit.

### Partially verified / not tested

- `embeddinggemma` is configured but absent from `ollama list`; a real embedding request returned 404. No model was downloaded. Disk availability was checked, but RAM inspection was unavailable. Consequently actual Chroma indexing/retrieval using real Ollama embeddings, including permission-denied and revoked-document queries with real vectors, was not run. Existing MySQL ACL tests used a deterministic vector fake.
- A second full MySQL suite after the acknowledgement migration and final cleanup changes was not run. The subsequent MySQL command was blocked by the approval service usage limit; ordinary sandbox access to `127.0.0.1:3306` was denied. The attempted Alembic `current` and `check` commands likewise could not connect. The last known successful `current/check` was at `fd0bce83dde2`; the additive upgrade command applied `0f6a1d2c4b90`, but post-upgrade current/drift was not independently confirmed.
- Existing data counts could not be queried in the final verification window. The applied migration contains only additive creates, with no update/delete/drop operations; earlier fixture cleanup removed only generated test rows verified by their unique test markers.
- The document write/revoke race fix was compiled but not exercised with a concurrent live-MySQL test. Broader lifecycle, lock-order, failure, and security edge cases remain incompletely audited.

### Exact checkpoint and remaining work

- Last successfully applied Alembic revision: `0f6a1d2c4b90` (application command succeeded; `alembic current` not rerun afterward).
- Last full MySQL suite: 43 passed before latest outbox changes. Latest local-only suite: 4 passed. Latest Python compile and dependency check: passed. Latest frontend build: passed.
- Blockers: install/verify the approved local `embeddinggemma` model after checking RAM/disk with the user’s local environment; run real embedding/index/query and live permission-revocation tests; rerun full MySQL suite and Alembic current/check with database access; complete the document concurrency and broader security audit.
- **Phase 2 is not ready for frontend integration** until the blocked MySQL and real embedding checks pass.

## Final blocker continuation — 2026-11-09

**Status: still not ready for frontend integration.** Safe local checks completed; live MySQL and real embedding verification remain blocked by this environment.

### Implemented / reviewed

- Added a MySQL integration scenario for the document grant-revocation/write race. Revocation holds the document row lock while a concurrent writer attempts an update; the expected result is denial, no content version change, and stale RAG chunks. This exercises the existing document-lock/recheck behavior; it does not alter production data outside its uniquely identified test fixture.
- Strengthened the MySQL outbox integration scenario to check delayed transactions, restart/replay, duplicate acknowledgements, consumer-specific acknowledgements, and cleanup retention until every active consumer has acknowledged. The implementation reviewed uses per-consumer acknowledgements, a 15-minute consumer lease, bounded cleanup, and retains unacknowledged events. The updated MySQL tests have not been run in this continuation.
- Re-reviewed authentication/session handling, database-backed rate limiting, organization/resource authorization, document and meeting-note ACL/version checks, RAG hydration, WebSocket outbox authorization, notification recipient scope, analytics access, transaction boundaries, and sensitive-data logging. This static review found no confirmed critical/high issue, but is not a substitute for complete live concurrency/security testing.
- The official Ollama library lists `embeddinggemma` as a 300M parameter model with a 622 MB default artifact. Local available GPU memory was about 3.9 GB, but system RAM could not be queried and the default C: drive had about 2.1 GB free. No model was downloaded because runtime headroom and model-store capacity were not established. See [Ollama EmbeddingGemma](https://ollama.com/library/embeddinggemma).

### Tested in this continuation

- Python compilation: `.venv\Scripts\python.exe -m compileall -q app tests` — passed, including the new MySQL test code.
- Local tests: `test_websocket_outbox.py`, `test_ai_query.py`, and `test_rag_vector_store.py` — **4 passed**.
- `pip check` — no broken requirements.
- Pytest collection — **44 tests collected**.
- Alembic script graph: `alembic heads` — `0f6a1d2c4b90 (head)`. This verifies the repository migration head only; it does not verify the live database revision.
- Frontend `npm run build` — TypeScript and Vite production build passed. No frontend source was changed.
- `git status` still shows the project files as untracked on `main`; the repository has no commit/HEAD baseline. `.gitignore` excludes `.env`, virtual environments, generated assets and local Chroma storage. No commit was created. A committed-secret scan cannot be meaningful without a commit baseline.

### Blocked / not verified

- Full backend suite did not finish in the restricted environment; the run produced no test results before it was interrupted. Do not count it as passed. Prior checkpoint results remain historical only.
- Live MySQL integration tests, including updated outbox recovery/acknowledgement and document grant-revocation concurrency scenarios, were not run. Current environment denied local MySQL socket access; an escalation attempt was rejected by the approval service usage limit, and was not retried.
- `alembic current` and `alembic check` could not be rerun against MySQL, so the database's current revision and schema drift after `0f6a1d2c4b90` are unconfirmed. The prior checkpoint recorded the additive upgrade as applied, but that is not independent post-upgrade verification.
- Ollama chat had previously returned `BLUE-17` using installed `llama3.2:1b`; the configured `embeddinggemma` was absent and returned 404. Real embedding generation, vector indexing/retrieval, and real-model permission-denied/revocation scenarios remain untested. No paid APIs or model downloads were used.
- Final data counts were not queried. Migration `0f6a1d2c4b90` is additive (creates consumer/acknowledgement tables and indexes); no reset/drop/truncate was run. Therefore no evidence of lost existing data was observed, but final live data preservation was not independently checked.

### Exact local verification commands

Run these from PowerShell on a machine with the configured MySQL server running and credentials present in `backend/.env`:

```powershell
Set-Location D:\TeamOS\backend
$env:TEAMOS_MYSQL_INTEGRATION = "1"
.\.venv\Scripts\python.exe -m pytest -q tests\test_mysql_messaging_meetings_integration.py tests\test_mysql_documents_integration.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\alembic.exe check
Remove-Item Env:TEAMOS_MYSQL_INTEGRATION
```

To finish the Ollama checks after confirming adequate RAM and model-store disk space (or configuring Ollama's model directory on a drive with sufficient capacity):

```powershell
ollama list
ollama pull embeddinggemma
Set-Location D:\TeamOS\backend
.\.venv\Scripts\python.exe -m pytest -q tests\test_ai_query.py tests\test_rag_vector_store.py
```

These commands are instructions only; they were not run here. **Phase 2 remains incomplete and is not ready for frontend integration** until the live MySQL suite and current/check pass, the added MySQL concurrency scenarios pass, actual Ollama embeddings and RAG permission/revocation flows pass, and remaining audit limitations are addressed.
