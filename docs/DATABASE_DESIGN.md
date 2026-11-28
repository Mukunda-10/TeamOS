# TeamOS Migration-Ready Database Contract

## 1. Scope and conventions

This is a logical, table-level contract for the initial MySQL schema, not a migration or executable DDL. Names are snake_case. UUID identifiers use `BINARY(16)`; use application-side UUID generation unless a later implementation decision specifies otherwise. Timestamps use `DATETIME(6)` in UTC. Status and type values use `VARCHAR` with application validation and database `CHECK` constraints where supported. Boolean fields use `BOOLEAN NOT NULL DEFAULT FALSE`. `JSON` is used only for non-authoritative metadata. Unless stated otherwise, tables have a `created_at DATETIME(6) NOT NULL` defaulting to the current UTC timestamp and an `updated_at DATETIME(6) NOT NULL` set on insert/update.

Composite foreign keys and unique constraints include `organization_id` for tenant-owned relationships. All tenant-owned rows have a non-null `organization_id`. The common unique key `(organization_id, id)` is declared on tenant-owned parent tables to support composite foreign keys, even when `id` is already the primary key. MySQL's exact support and behavior for `CHECK` constraints must be confirmed against the deployed version before migration generation.

Delete policy: hard deletion is restricted for identity, organization, membership, role, permission, audit, and collaboration records that may be referenced or audited. Use status/timestamp soft deletion for user-visible records, and exclude inactive/deleted rows from authorization immediately. Explicit cascade behavior is listed per table; no cross-tenant or externally stored content is deleted by an implicit cascade.

## 2. Identity, organization, authorization, and onboarding tables

### `users`

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK; application-generated UUID |
| `full_name` | `VARCHAR(200)` | No | User's display name; trimmed on registration |
| `email` | `VARCHAR(320)` | No | — |
| `normalized_email` | `VARCHAR(320)` | No | Trimmed, Unicode case-folded address used for uniqueness |
| `password_hash` | `VARCHAR(255)` | Yes | Null only for invitation-created/passwordless-pending account; Argon2id encoded hash |
| `status` | `VARCHAR(24)` | No | `active`; allowed: `pending`, `active`, `deactivated`; new self-registrations are active |
| `deactivated_at` | `DATETIME(6)` | Yes | — |
| `created_at`, `updated_at` | `DATETIME(6)` | No | UTC timestamps |

PK: `id`. Unique: `normalized_email`. Indexes: `status`; `created_at`. FKs: none. Delete: `RESTRICT`; deactivation sets status/timestamp and revokes all sessions.

### `organizations`

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK; application-generated UUID |
| `name` | `VARCHAR(200)` | No | — |
| `join_code` | `VARCHAR(15)` | No | Unique generated `TM-` code with 12 cryptographically random base-32 characters; public discovery handle, not the internal UUID |
| `allow_join_requests` | `BOOLEAN` | No | `TRUE`; disabling blocks new requests only |
| `owner_membership_id` | `BINARY(16)` | Yes | Null only during creation transaction; final active organizations require an owner |
| `status` | `VARCHAR(24)` | No | `provisioning`; allowed: `provisioning`, `active`, `suspended`, `closed` |
| `created_at`, `updated_at` | `DATETIME(6)` | No | UTC timestamps |
| `deleted_at` | `DATETIME(6)` | Yes | Soft-close marker; retain identity |

PK: `id`. Unique: `(id)` (supports tenant composite FKs), `join_code`. Indexes: `(status)`. FKs: `(id, owner_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`, nullable during provisioning; create the constraint after the membership table exists). Delete: `RESTRICT`; close/suspend through status, never cascade-delete tenant data. Backend transaction must set the owner and change status from `provisioning` to `active` before commit. Existing rows receive unique generated codes in migration `3f9a71c2e6d4` before `join_code` becomes non-null.

### `permissions`

Global permission catalog; keys are stable, code-owned identifiers such as `task.read` and `member.manage`.

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK |
| `permission_key` | `VARCHAR(120)` | No | — |
| `description` | `VARCHAR(500)` | No | — |
| `created_at` | `DATETIME(6)` | No | UTC timestamp |

PK: `id`. Unique: `permission_key`. Indexes: none beyond unique key. FKs: none. Delete: `RESTRICT`; permissions are retired, not removed while referenced.

### `roles`

Organization-scoped roles. Built-in role rows are seeded for each organization; the global permission catalog supplies their permission keys.

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK |
| `organization_id` | `BINARY(16)` | No | Tenant |
| `name` | `VARCHAR(80)` | No | — |
| `is_system` | `BOOLEAN` | No | `FALSE`; built-in roles marked true |
| `created_at`, `updated_at` | `DATETIME(6)` | No | UTC timestamps |

PK: `id`. Unique: `(organization_id, id)`, `(organization_id, name)`. Indexes: `(organization_id)`. FKs: `organization_id -> organizations.id` (`RESTRICT`). Delete: `RESTRICT`; remove role assignments before retiring a custom role, never cascade from organization.

### `role_permissions`

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `organization_id` | `BINARY(16)` | No | Tenant |
| `role_id` | `BINARY(16)` | No | Organization-scoped role |
| `permission_id` | `BINARY(16)` | No | Global permission |
| `created_at` | `DATETIME(6)` | No | UTC timestamp |

PK: `(organization_id, role_id, permission_id)`. Unique: PK. Indexes: `(permission_id)`. FKs: `(organization_id, role_id) -> roles(organization_id, id)` (`CASCADE` only when explicitly removing the role-permission association through role retirement); `permission_id -> permissions.id` (`RESTRICT`). Delete: role-permission associations may cascade when a role is explicitly deleted; permission deletion is restricted.

### `organization_memberships`

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK |
| `organization_id` | `BINARY(16)` | No | Tenant |
| `user_id` | `BINARY(16)` | No | Global identity |
| `role_id` | `BINARY(16)` | No | Role in this organization |
| `status` | `VARCHAR(24)` | No | `active`; allowed: `active`, `suspended`, `removed` |
| `joined_at` | `DATETIME(6)` | Yes | Set on activation |
| `deactivated_at` | `DATETIME(6)` | Yes | Set on suspension/removal |
| `created_at`, `updated_at` | `DATETIME(6)` | No | UTC timestamps |

PK: `id`. Unique: `(organization_id, id)`, `(organization_id, user_id)`. Indexes: `(organization_id, status)`, `(user_id, status)`. FKs: `organization_id -> organizations.id` (`RESTRICT`); `user_id -> users.id` (`RESTRICT`); `(organization_id, role_id) -> roles(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; suspend/remove by status and revoke affected sessions. The unique membership row may be reactivated rather than recreated.

### `organization_invitations`

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK |
| `organization_id` | `BINARY(16)` | No | Tenant |
| `email` | `VARCHAR(320)` | No | Invited address |
| `normalized_email` | `VARCHAR(320)` | No | Canonical form |
| `role_id` | `BINARY(16)` | No | Role assigned on acceptance |
| `token_hash` | `BINARY(32)` | No | SHA-256 hash of high-entropy one-time random token; never store raw token |
| `invited_by_membership_id` | `BINARY(16)` | No | Active authorized inviter |
| `status` | `VARCHAR(24)` | No | `pending`; allowed: `pending`, `accepted`, `expired`, `revoked` |
| `expires_at` | `DATETIME(6)` | No | Invitation expiry |
| `accepted_by_user_id` | `BINARY(16)` | Yes | Account that accepted |
| `accepted_at` | `DATETIME(6)` | Yes | — |
| `created_at` | `DATETIME(6)` | No | UTC timestamp |

PK: `id`. Unique: `token_hash`. Indexes: `(organization_id, normalized_email, status)`, `(organization_id, expires_at, status)`. FKs: `organization_id -> organizations.id` (`RESTRICT`); `(organization_id, role_id) -> roles(organization_id, id)` (`RESTRICT`); `(organization_id, invited_by_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`); `accepted_by_user_id -> users.id` (`RESTRICT`). Delete: `RESTRICT`; revoke/expire by status, retain for audit.

### `organization_join_requests`

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK; application-generated UUID |
| `organization_id` | `BINARY(16)` | No | Requested tenant |
| `user_id` | `BINARY(16)` | No | Requesting global user |
| `status` | `VARCHAR(24)` | No | `pending`; allowed: `pending`, `approved`, `rejected`, `cancelled` |
| `pending_user_id` | `BINARY(16)` | Yes | Stored generated column: user ID only while status is pending; null for terminal requests |
| `requested_at` | `DATETIME(6)` | No | UTC current timestamp |
| `reviewed_by` | `BINARY(16)` | Yes | Reviewer user ID; must be an authorized active organization member at decision time |
| `reviewed_at` | `DATETIME(6)` | Yes | Set for approval/rejection; not applicant cancellation |

PK: `id`. Unique: `(organization_id, pending_user_id)` permits one pending request per user/organization while retaining multiple terminal history records. Indexes: `(organization_id, status, requested_at)`, `(user_id, status, requested_at)`. FKs: `organization_id -> organizations.id` (`RESTRICT`); `user_id -> users.id` (`RESTRICT`); `reviewed_by -> users.id` (`RESTRICT`). Check: status set above. Delete: `RESTRICT`; keep request history and transition pending rows to a terminal state. The application locks the organization/request rows and rechecks active membership before approval. No role is stored or accepted from the applicant; approval uses the built-in Employee role.

### `auth_sessions`

One row per refresh-token family/device session. JWT access tokens contain `sub` and `sid`; protected requests check that the session and user remain active, so revocation takes effect before access-token expiry.

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK; session ID (`sid`) |
| `user_id` | `BINARY(16)` | No | Session owner |
| `current_refresh_hash` | `BINARY(32)` | No | SHA-256 hash of current opaque random refresh token |
| `csrf_token_hash` | `BINARY(32)` | No | SHA-256 hash of current synchronizer CSRF token |
| `created_at` | `DATETIME(6)` | No | UTC timestamp |
| `last_used_at` | `DATETIME(6)` | No | Login time initially; updated on successful refresh |
| `expires_at` | `DATETIME(6)` | No | Creation + 30 days; absolute lifetime never extended by rotation |
| `revoked_at` | `DATETIME(6)` | Yes | — |
| `revoke_reason` | `VARCHAR(40)` | Yes | e.g. logout, reuse, deactivation, admin |

PK: `id`. Unique: `current_refresh_hash`. Indexes: `(user_id, revoked_at)`, `(expires_at)`. FKs: `user_id -> users.id` (`RESTRICT`). Delete: `RESTRICT`; revoke in place and retain through token lifetime/audit period. The row is the refresh-token family and JWT `sid`; the CSRF cookie value is never stored, only its hash.

### `refresh_token_history`

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK |
| `auth_session_id` | `BINARY(16)` | No | Token family |
| `token_hash` | `BINARY(32)` | No | Previously issued refresh-token hash |
| `issued_at` | `DATETIME(6)` | No | UTC timestamp |
| `consumed_at` | `DATETIME(6)` | No | Rotation time |

PK: `id`. Unique: `token_hash`. Indexes: `(auth_session_id, consumed_at)`. FKs: `auth_session_id -> auth_sessions.id` (`CASCADE` only when an expired session and its history are purged under retention policy). Delete: retention-based purge only after session expiry/reuse-detection window.

### `audit_events`

| Column | Type | Null | Default / rule |
| --- | --- | --- | --- |
| `id` | `BINARY(16)` | No | PK |
| `organization_id` | `BINARY(16)` | No | Tenant |
| `actor_membership_id` | `BINARY(16)` | Yes | Null for system actor |
| `action` | `VARCHAR(120)` | No | Stable action key |
| `target_type` | `VARCHAR(80)` | No | e.g. document, membership |
| `target_id` | `BINARY(16)` | Yes | Target identifier; polymorphic, intentionally no FK |
| `details` | `JSON` | No | Minimal, non-secret metadata |
| `created_at` | `DATETIME(6)` | No | UTC timestamp |

PK: `id`. Unique: `(organization_id, id)`. Indexes: `(organization_id, created_at)`, `(organization_id, actor_membership_id, created_at)`, `(organization_id, target_type, target_id)`. FKs: `organization_id -> organizations.id` (`RESTRICT`); `(organization_id, actor_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`, nullable actor). Delete: `RESTRICT`; append-only, retention governed by policy.

## 3. Collaboration resource tables

For the tables below, every `organization_id` is `BINARY(16) NOT NULL` and has an FK to `organizations.id` with `RESTRICT`; every tenant parent declares unique `(organization_id, id)`. Unless specified otherwise, each table has `id BINARY(16) NOT NULL` as PK and UTC `created_at`, `updated_at DATETIME(6) NOT NULL` timestamps. No implicit hard delete of collaboration content; set `deleted_at`/inactive status where provided. Parent resource deletion is `RESTRICT` until children are explicitly archived/removed.

### `teams`

Columns: `id` PK; `organization_id`; `name VARCHAR(160) NOT NULL`; `description TEXT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'active'`; `created_by_membership_id BINARY(16) NOT NULL`; `lead_membership_id BINARY(16) NULL`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`, `(organization_id, name)`. Indexes: `(organization_id, status)`, and MySQL's FK-supporting `(organization_id, created_by_membership_id)` index. FKs: org as above; `(organization_id, created_by_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`); `(organization_id, id, lead_membership_id) -> team_memberships(organization_id, team_id, organization_membership_id)` (`RESTRICT`, nullable). Delete: `RESTRICT`; soft-delete team after memberships/resources are handled. The lead composite FK ensures the assigned lead is a member of that exact team.

### `team_memberships`

Columns: `id` PK; `organization_id`; `team_id BINARY(16) NOT NULL`; `organization_membership_id BINARY(16) NOT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'active'`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`, `(organization_id, team_id, organization_membership_id)`. Indexes: `(organization_id, organization_membership_id, status)`. FKs: `(organization_id, team_id) -> teams(organization_id, id)` (`RESTRICT`); `(organization_id, organization_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; deactivate membership. Active organization members with `teams.read` can read teams when no team-membership row exists. Any existing row is authoritative and must have an active status and matching read grant. Team writes require explicit `teams.manage`; team membership never grants private-channel/document access.

### `team_member_permissions`

Columns: `organization_id`; `team_membership_id BINARY(16) NOT NULL`; `permission_id BINARY(16) NOT NULL`; `created_at DATETIME(6) NOT NULL`.

PK/unique: `(organization_id, team_membership_id, permission_id)`. Indexes: `(permission_id)`. FKs: `(organization_id, team_membership_id) -> team_memberships(organization_id, id)` (`CASCADE` association row only); `permission_id -> permissions.id` (`RESTRICT`). Delete: association rows cascade only on explicit team-membership removal.

### `projects`

Columns: `id` PK; `organization_id`; `name VARCHAR(200) NOT NULL`; `description TEXT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'active'`; `team_id BINARY(16) NULL`; `created_by_membership_id BINARY(16) NOT NULL`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`, `(organization_id, name)`. Indexes: `(organization_id, status)`, `(organization_id, team_id)`, and MySQL's FK-supporting `(organization_id, created_by_membership_id)` index. FKs: `(organization_id, team_id) -> teams(organization_id, id)` (`RESTRICT`, nullable); `(organization_id, created_by_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; soft-delete.

### `project_memberships`

Columns: `id` PK; `organization_id`; `project_id BINARY(16) NOT NULL`; `organization_membership_id BINARY(16) NOT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'active'`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`, `(organization_id, project_id, organization_membership_id)`. Indexes: `(organization_id, organization_membership_id, status)`. FKs: `(organization_id, project_id) -> projects(organization_id, id)` (`RESTRICT`); `(organization_id, organization_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; deactivate membership. Active organization members with the organization-level `projects.read` baseline can read projects when no project membership row exists. An existing row is authoritative: a removed row or missing `projects.read` grant denies read. Project writes require explicit `projects.manage` resource and organization permissions.

### `project_member_permissions`

Columns: `organization_id`; `project_membership_id BINARY(16) NOT NULL`; `permission_id BINARY(16) NOT NULL`; `created_at DATETIME(6) NOT NULL`.

PK/unique: `(organization_id, project_membership_id, permission_id)`. Indexes: `(permission_id)`. FKs: `(organization_id, project_membership_id) -> project_memberships(organization_id, id)` (`CASCADE` association row only); `permission_id -> permissions.id` (`RESTRICT`). Delete: association rows cascade only on explicit membership removal.

### `tasks`

Columns: `id` PK; `organization_id`; `title VARCHAR(300) NOT NULL`; `description TEXT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'todo'`; `priority VARCHAR(24) NOT NULL DEFAULT 'normal'`; `project_id BINARY(16) NULL`; `team_id BINARY(16) NULL`; `inherit_project_access BOOLEAN NOT NULL DEFAULT TRUE`; `inherit_team_access BOOLEAN NOT NULL DEFAULT FALSE`; `created_by_membership_id BINARY(16) NOT NULL`; `assignee_membership_id BINARY(16) NULL`; `due_at DATETIME(6) NULL`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`. Indexes: `(organization_id, project_id, status)`, `(organization_id, team_id, status)`, `(organization_id, assignee_membership_id, status)`, `(organization_id, due_at)`, and MySQL's FK-supporting `(organization_id, created_by_membership_id)` index. FKs: `(organization_id, project_id) -> projects(organization_id, id)` (`RESTRICT`, nullable); `(organization_id, team_id) -> teams(organization_id, id)` (`RESTRICT`, nullable); `(organization_id, created_by_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`); `(organization_id, assignee_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`, nullable). Delete: `RESTRICT`; soft-delete task. The composite assignee FK ensures an assignee is a member of the task's organization; active membership is additionally checked by backend authorization. Project inheritance defaults on for new tasks; migration `6d2b94f8c1a7` changes only the column default and does not rewrite existing task rows. Existing false values remain explicit restrictions and can be changed individually by an authorized task editor. An explicit task-membership row overrides inherited read access, including a removed row or missing `tasks.read` grant.

### `task_memberships`

Columns: `id` PK; `organization_id`; `task_id BINARY(16) NOT NULL`; `organization_membership_id BINARY(16) NOT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'active'`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`, `(organization_id, task_id, organization_membership_id)`. Indexes: `(organization_id, organization_membership_id, status)`. FKs: `(organization_id, task_id) -> tasks(organization_id, id)` (`RESTRICT`); `(organization_id, organization_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; deactivate membership. Project/team parent access is inherited only when the corresponding task flag is true.

### `task_member_permissions`

Columns: `organization_id`; `task_membership_id BINARY(16) NOT NULL`; `permission_id BINARY(16) NOT NULL`; `created_at DATETIME(6) NOT NULL`.

PK/unique: `(organization_id, task_membership_id, permission_id)`. Indexes: `(permission_id)`. FKs: `(organization_id, task_membership_id) -> task_memberships(organization_id, id)` (`CASCADE` association row only); `permission_id -> permissions.id` (`RESTRICT`). Delete: association rows cascade only on explicit membership removal.

### `task_comments`

Columns: `id` PK; `organization_id`; `task_id BINARY(16) NOT NULL`; `author_membership_id BINARY(16) NOT NULL`; `body TEXT NOT NULL`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`. Indexes: `(organization_id, task_id, created_at)`. FKs: `(organization_id, task_id) -> tasks(organization_id, id)` (`RESTRICT`); `(organization_id, author_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; soft-delete comment.

### `conversations`

Columns: `id` PK; `organization_id`; `kind VARCHAR(24) NOT NULL` (`channel` or `direct`); `name VARCHAR(160) NULL`; `is_private BOOLEAN NOT NULL DEFAULT TRUE`; `created_by_membership_id BINARY(16) NOT NULL`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`. Indexes: `(organization_id, kind, is_private)`. FKs: `(organization_id, created_by_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; soft-delete. Direct conversations are private; administrators have no implicit message-read permission.

### `conversation_memberships`

Columns: `id` PK; `organization_id`; `conversation_id BINARY(16) NOT NULL`; `organization_membership_id BINARY(16) NOT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'active'`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`, `(organization_id, conversation_id, organization_membership_id)`. Indexes: `(organization_id, organization_membership_id, status)`. FKs: `(organization_id, conversation_id) -> conversations(organization_id, id)` (`RESTRICT`); `(organization_id, organization_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; deactivate membership.

### `conversation_member_permissions`

Columns: `organization_id`; `conversation_membership_id BINARY(16) NOT NULL`; `permission_id BINARY(16) NOT NULL`; `created_at DATETIME(6) NOT NULL`.

PK/unique: `(organization_id, conversation_membership_id, permission_id)`. Indexes: `(permission_id)`. FKs: `(organization_id, conversation_membership_id) -> conversation_memberships(organization_id, id)` (`CASCADE` association row only); `permission_id -> permissions.id` (`RESTRICT`). Delete: association rows cascade only on explicit membership removal.

### `messages`

Columns: `id` PK; `organization_id`; `conversation_id BINARY(16) NOT NULL`; `author_membership_id BINARY(16) NOT NULL`; `body TEXT NOT NULL`; timestamps; `edited_at DATETIME(6) NULL`; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`. Indexes: `(organization_id, conversation_id, created_at)`. FKs: `(organization_id, conversation_id) -> conversations(organization_id, id)` (`RESTRICT`); `(organization_id, author_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; soft-delete message; retrieval from messages is out of initial RAG scope.

### `websocket_outbox_events`

Transactional event ledger for multi-instance WebSocket fan-out. It stores identifiers only; each receiving API instance loads the message after rechecking the live session and conversation participant.

| Column | Type | Nullable | Key / constraints | Default |
|---|---|---:|---|---|
| `id` | `BIGINT UNSIGNED` | No | PK, auto-increment | — |
| `organization_id` | `BINARY(16)` | No | FK component | — |
| `conversation_id` | `BINARY(16)` | No | FK component | — |
| `message_id` | `BINARY(16)` | No | FK component | — |
| `event_type` | `VARCHAR(80)` | No | — | `message.created` |
| `created_at` | `DATETIME(6)` | No | — | current timestamp |
| `expires_at` | `DATETIME(6)` | No | — | application-set, seven days after creation |

FKs: `(organization_id, conversation_id) -> conversations(organization_id, id)` and `(organization_id, message_id) -> messages(organization_id, id)`, both `RESTRICT`. Indexes: `(expires_at)` for cleanup and `(organization_id, conversation_id, id)` for scoped operations. Delete: a bounded retention worker may delete only expired events acknowledged by all currently leased consumers. Conversation/message deletion is restricted while referenced. Pollers use a 250 ms interval and a 500-row batch, selecting events without an acknowledgement for their consumer rather than relying on an ID/time high-water mark. Persisted message history supports reconnect recovery. Event rows never establish authorization.

### `websocket_outbox_consumers`

One row per API process instance. `consumer_id VARCHAR(64) NOT NULL` is the PK and uses a fresh random instance identity; `last_seen_at DATETIME(6) NOT NULL` defaults to current timestamp and has index `ix_ws_outbox_consumer_seen`. Pollers heartbeat every five seconds. After the 15-minute lease, a stale consumer is retired only after an active replacement has acknowledged every event the stale consumer left pending. Until then, its outstanding acknowledgements protect those events from cleanup. Retiring a recovered consumer cascades only its acknowledgement records; persisted message history remains the client reconnect recovery path.

### `websocket_outbox_acknowledgements`

Per-consumer processing acknowledgement. Columns: `consumer_id VARCHAR(64) NOT NULL`, `event_id BIGINT UNSIGNED NOT NULL`, `acked_at DATETIME(6) NOT NULL` default current timestamp. PK `(consumer_id, event_id)` makes repeated acknowledgement idempotent. FKs: `consumer_id -> websocket_outbox_consumers.consumer_id` and `event_id -> websocket_outbox_events.id`, both `CASCADE`; index `(event_id)`. Events remain pending until every registered consumer has acknowledged them; a restarted process replays retained events before a stale consumer can be retired. Expired events are deleted only if they have at least one acknowledgement and no registered consumer is missing one. Duplicate delivery is suppressed per live socket using the durable message ID; reconnecting clients recover from persisted message history.

### `meetings`

Columns: `id` PK; `organization_id`; `title VARCHAR(240) NOT NULL`; `description TEXT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'scheduled'`; `starts_at DATETIME(6) NOT NULL`; `ends_at DATETIME(6) NOT NULL`; `project_id BINARY(16) NULL`; `team_id BINARY(16) NULL`; `created_by_membership_id BINARY(16) NOT NULL`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`. Indexes: `(organization_id, starts_at, status)`, `(organization_id, project_id)`, `(organization_id, team_id)`. FKs: `(organization_id, project_id) -> projects(organization_id, id)` (`RESTRICT`, nullable); `(organization_id, team_id) -> teams(organization_id, id)` (`RESTRICT`, nullable); `(organization_id, created_by_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; soft-delete.

### `meeting_participants`

Columns: `id` PK; `organization_id`; `meeting_id BINARY(16) NOT NULL`; `organization_membership_id BINARY(16) NOT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'invited'`; `participant_role VARCHAR(24) NOT NULL DEFAULT 'attendee'`; timestamps.

Unique: `(organization_id, id)`, `(organization_id, meeting_id, organization_membership_id)`. Indexes: `(organization_id, organization_membership_id, status)`. FKs: `(organization_id, meeting_id) -> meetings(organization_id, id)` (`RESTRICT`); `(organization_id, organization_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; deactivate/decline participant. Participation determines resource audience only; operation permissions are explicit in `meeting_participant_permissions`.

### `meeting_participant_permissions`

Columns: `organization_id`; `meeting_participant_id BINARY(16) NOT NULL`; `permission_id BINARY(16) NOT NULL`; `created_at DATETIME(6) NOT NULL`.

PK/unique: `(organization_id, meeting_participant_id, permission_id)`. Indexes: `(permission_id)`. FKs: `(organization_id, meeting_participant_id) -> meeting_participants(organization_id, id)` (`CASCADE` association row only); `permission_id -> permissions.id` (`RESTRICT`). Delete: association rows cascade only on explicit participant removal.

### `meeting_notes`

One current note body per meeting in the initial model; revision history remains a future extension.

Columns: `id` PK; `organization_id`; `meeting_id BINARY(16) NOT NULL`; `body MEDIUMTEXT NOT NULL`; `inherit_participant_access BOOLEAN NOT NULL DEFAULT FALSE`; `content_version BIGINT UNSIGNED NOT NULL DEFAULT 1`; `acl_version BIGINT UNSIGNED NOT NULL DEFAULT 1`; `updated_by_membership_id BINARY(16) NOT NULL`; timestamps; `deleted_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`, `(organization_id, meeting_id)`. Indexes: `(organization_id, updated_at)`. FKs: `(organization_id, meeting_id) -> meetings(organization_id, id)` (`RESTRICT`); `(organization_id, updated_by_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; soft-delete and invalidate linked RAG chunks. Content edits increment `content_version`; ACL changes increment `acl_version`.

### `meeting_note_memberships`

Explicit direct note audience. Meeting participation alone does not imply access unless `meeting_notes.inherit_participant_access=TRUE`; in that case the backend requires the meeting participant's current meeting-level notes permission as well as the organization baseline.

Columns: `id` PK; `organization_id`; `meeting_note_id BINARY(16) NOT NULL`; `organization_membership_id BINARY(16) NOT NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'active'`; timestamps.

Unique: `(organization_id, id)`, `(organization_id, meeting_note_id, organization_membership_id)`. Indexes: `(organization_id, organization_membership_id, status)`. FKs: `(organization_id, meeting_note_id) -> meeting_notes(organization_id, id)` (`RESTRICT`); `(organization_id, organization_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; deactivate access and increment note `acl_version`.

### `meeting_note_member_permissions`

Columns: `organization_id`; `meeting_note_membership_id BINARY(16) NOT NULL`; `permission_id BINARY(16) NOT NULL`; `created_at DATETIME(6) NOT NULL`.

PK/unique: `(organization_id, meeting_note_membership_id, permission_id)`. Indexes: `(permission_id)`. FKs: `(organization_id, meeting_note_membership_id) -> meeting_note_memberships(organization_id, id)` (`CASCADE` association row only); `permission_id -> permissions.id` (`RESTRICT`). Delete: association rows cascade only on explicit membership removal.

### `documents`

Columns: `id` PK; `organization_id`; `title VARCHAR(300) NOT NULL`; `description VARCHAR(5000) NULL`; `original_filename VARCHAR(255) NULL`; `file_extension VARCHAR(12) NULL`; `mime_type VARCHAR(100) NULL`; `file_size_bytes BIGINT UNSIGNED NULL`; `file_storage_key VARCHAR(1024) NULL`; `processing_status VARCHAR(24) NOT NULL DEFAULT 'ready'` constrained to `uploaded|processing|ready|failed`; `status VARCHAR(24) NOT NULL DEFAULT 'active'`; `owner_membership_id BINARY(16) NOT NULL`; `project_id BINARY(16) NULL`; `team_id BINARY(16) NULL`; `inherit_project_access BOOLEAN NOT NULL DEFAULT FALSE`; `storage_key VARCHAR(1024) NOT NULL` (extracted text); `content_version BIGINT UNSIGNED NOT NULL DEFAULT 1`; `acl_version BIGINT UNSIGNED NOT NULL DEFAULT 1`; timestamps; `deleted_at DATETIME(6) NULL`.

The nullable original-file fields are additive in migration `b3a81d5e90c2`; existing text-only rows remain valid and receive the compatibility processing status `ready`. Original bytes are kept under a generated private storage key separate from the extracted text key. `file_size_bytes` reflects original bytes; the detected content type is server-derived.

Unique: `(organization_id, id)`. Indexes: `(organization_id, status)`, `(organization_id, project_id)`, `(organization_id, team_id)`. FKs: `(organization_id, owner_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`); `(organization_id, project_id) -> projects(organization_id, id)` (`RESTRICT`, nullable); `(organization_id, team_id) -> teams(organization_id, id)` (`RESTRICT`, nullable). Delete: `RESTRICT`; soft-delete, revoke access immediately, then remove binary and vector content under retention policy. Team membership does not confer document access. Project members receive access only when `inherit_project_access=TRUE`.

### `document_grants`

An explicit resource audience grant. Exactly one of `organization_membership_id`, `team_id`, or `project_id` must be set. A grant never overrides active organization membership or the role's baseline operation permission. Team grants apply only to the explicitly granted document, not all documents.

Columns: `id` PK; `organization_id`; `document_id BINARY(16) NOT NULL`; `organization_membership_id BINARY(16) NULL`; `team_id BINARY(16) NULL`; `project_id BINARY(16) NULL`; `status VARCHAR(24) NOT NULL DEFAULT 'active'`; `created_by_membership_id BINARY(16) NOT NULL`; timestamps; `revoked_at DATETIME(6) NULL`.

Unique: `(organization_id, id)`. Add three unique keys `(organization_id, document_id, organization_membership_id)`, `(organization_id, document_id, team_id)`, `(organization_id, document_id, project_id)` (MySQL allows multiple NULLs). Check: exactly one audience FK is non-null. Indexes: `(organization_id, document_id, status)`, `(organization_id, organization_membership_id, status)`, `(organization_id, team_id, status)`, `(organization_id, project_id, status)`. FKs: `(organization_id, document_id) -> documents(organization_id, id)` (`RESTRICT`); `(organization_id, organization_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`); `(organization_id, team_id) -> teams(organization_id, id)` (`RESTRICT`); `(organization_id, project_id) -> projects(organization_id, id)` (`RESTRICT`); `(organization_id, created_by_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`). Delete: `RESTRICT`; revoke in place and bump document ACL version.

### `document_grant_permissions`

Columns: `organization_id`; `document_grant_id BINARY(16) NOT NULL`; `permission_id BINARY(16) NOT NULL`; `created_at DATETIME(6) NOT NULL`.

PK/unique: `(organization_id, document_grant_id, permission_id)`. Indexes: `(permission_id)`. FKs: `(organization_id, document_grant_id) -> document_grants(organization_id, id)` (`CASCADE` association row only); `permission_id -> permissions.id` (`RESTRICT`). Delete: association rows cascade only when a grant is explicitly removed. Grant permissions narrow document operations and do not grant organization-level permission.

### `notifications`

Recipient-scoped notifications; they contain no private message body or document content. The polymorphic target is a reference only and must be re-authorized before navigation.

Columns: `id` PK; `organization_id`; `recipient_membership_id BINARY(16) NOT NULL`; `actor_membership_id BINARY(16) NULL`; `notification_type VARCHAR(120) NOT NULL`; `target_type VARCHAR(80) NOT NULL`; `target_id BINARY(16) NULL`; `payload JSON NOT NULL` (minimal non-secret labels only); `read_at DATETIME(6) NULL`; `created_at DATETIME(6) NOT NULL`.

Unique: `(organization_id, id)`. Indexes: `(organization_id, recipient_membership_id, created_at)`, `(organization_id, recipient_membership_id, read_at)`. FKs: `organization_id -> organizations.id` (`RESTRICT`); `(organization_id, recipient_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`); `(organization_id, actor_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`, nullable). Delete: `RESTRICT`; read state is updated by the recipient, with retention-based purge after its retention window.

## 4. RAG and AI audit tables

### `rag_chunks`

Initial sources are documents and meeting notes. Messages and other source types are future extensions. Persistent local Chroma with Ollama embeddings is the current development adapter; no production vector service is selected. Chroma stores organization/source IDs, source type, content/ACL versions and permission metadata as candidate filters. Relational metadata remains authoritative for tenant, source, current ACL version, and indexing state.

Columns: `id` PK; `organization_id`; `source_type VARCHAR(24) NOT NULL` (`document` or `meeting_note`); `source_id BINARY(16) NOT NULL`; `document_id BINARY(16) NULL`; `meeting_note_id BINARY(16) NULL`; `chunk_key VARCHAR(200) NOT NULL`; `content_version BIGINT UNSIGNED NOT NULL`; `source_acl_version BIGINT UNSIGNED NOT NULL`; `permission_metadata JSON NOT NULL` (index-time hint only, not an authorization source); `vector_ref VARCHAR(512) NOT NULL`; `index_status VARCHAR(24) NOT NULL DEFAULT 'pending'`; `created_at`, `updated_at DATETIME(6) NOT NULL`.

PK: `id`. Unique: `(organization_id, id)`, `(organization_id, source_type, source_id, content_version, chunk_key)`. Checks: exactly one of `document_id`/`meeting_note_id`; source type matches populated FK; `source_id` equals that source ID. Indexes: `(organization_id, source_type, source_id, index_status)`, `(organization_id, index_status)`. FKs: `(organization_id, document_id) -> documents(organization_id, id)` (`RESTRICT`); `(organization_id, meeting_note_id) -> meeting_notes(organization_id, id)` (`RESTRICT`); organization FK (`RESTRICT`). Delete: purge jobs explicitly remove chunk metadata before purging a source; source access changes mark chunks stale immediately and enqueue vector cleanup.

### `ai_interactions`

Columns: `id` PK; `organization_id`; `requester_membership_id BINARY(16) NOT NULL`; `status VARCHAR(24) NOT NULL`; `source_count SMALLINT UNSIGNED NOT NULL DEFAULT 0`; `created_at DATETIME(6) NOT NULL`; `completed_at DATETIME(6) NULL`; `metadata JSON NOT NULL` (minimal operational metadata; no prompt/response by default).

Unique: `(organization_id, id)`. Indexes: `(organization_id, requester_membership_id, created_at)`, `(organization_id, status, created_at)`. FKs: `(organization_id, requester_membership_id) -> organization_memberships(organization_id, id)` (`RESTRICT`); organization FK (`RESTRICT`). Delete: `RESTRICT`; retention/deletion governed by AI data policy.

## 5. Relationship and authorization contract

All resource membership tables reference `organization_memberships`, never a bare user ID. Every tenant relationship uses composite `(organization_id, parent_id)` foreign keys. In particular, `tasks(organization_id, project_id)` references `projects(organization_id, id)`, and `tasks(organization_id, assignee_membership_id)` references a membership in the same organization. Cross-organization assignments and links therefore fail at the database boundary.

Effective access requires: (1) an active user and active `organization_memberships` row; and (2) the organization role permission in `role_permissions`. Teams/projects default to read for active organization members when no resource membership decision exists; any existing resource row is authoritative, and read/write operations on it require the matching resource permission. Writes and administration always require an explicit resource grant. Project-linked tasks inherit project read by default, unless any task-specific membership row narrows or revokes that access. Parent inheritance follows the resource-specific rules; team membership never inherits private conversation or document access. Organization admin permissions authorize organizational management but do not imply private-message or private-document read. Exceptional access requires a dedicated permission, an explicit resource membership/grant, a reason, and an `audit_events` record; it follows the same backend checks and does not bypass organization membership.

Apply the same calculation before REST responses or mutations, WebSocket subscription or event delivery, and AI retrieval. A resource ID or vector result is never proof of access.

## 6. Onboarding and lifecycle transactions

### Initial owner

An authenticated creator starts organization creation. In one transaction, create the organization in `provisioning` status with a null owner pointer, seed its organization-scoped built-in roles and role-permission associations, create or resolve the global user, create the creator's active `organization_memberships` row with the Owner role, set `owner_membership_id`, then mark the organization active. Record the event in `audit_events`. The composite owner FK enforces same-organization ownership; backend transaction rules ensure active membership. No usable organization may exist without an active owner membership. Transfer of ownership requires an explicit transaction and audit record so the final active owner cannot be removed accidentally.

### Employee invitation

An active inviter with `member.invite` creates `organization_invitations`, specifying normalized email and a permitted organization role. Generate a cryptographically random one-time token, store only its SHA-256 hash, and set a finite expiry (initial default: 7 days). Deliver the raw token through the configured invitation channel; delivery provider is not selected here. Acceptance validates token hash, pending status, expiry, and matching email; create/resolve the global user, create or reactivate the organization membership with the invited role, mark invitation accepted, and write audit events atomically. Expired, revoked, or accepted tokens cannot be reused. Suspension/removal of a membership revokes sessions and disables resource access immediately.

## 7. Deletion, revocation, and RAG consistency

- Restrict hard deletes for organizations, users, memberships, roles, and durable collaboration records. Soft-delete or status-change records first; retention/purge jobs perform explicit dependency-aware cleanup.
- Membership suspension/removal invalidates sessions and authorization immediately. Resource membership/grant revocation and permission changes increment the relevant `acl_version` in the same transaction.
- Document/meeting-note content changes increment `content_version`; permission changes increment `acl_version`. Queue re-indexing after commit. Until refreshed, chunks whose content or ACL version does not match the live source are ineligible.
- For every AI query, resolve the requester's currently permitted source IDs/operations from MySQL before fetching chunk text. Vector search may return candidate IDs/scores only; before hydrating text or sending content to Ollama, re-check active organization membership, baseline role permission, current resource membership/grant and resource permission, source status, and matching ACL/content versions. The vector index's permission metadata is a filter hint, never authoritative. Thus a revocation excludes old chunks immediately even if physical index deletion is delayed.
- Source deletion marks the source inaccessible transactionally, invalidates chunks immediately, and queues vector/blob deletion. Failed cleanup must not restore eligibility. Re-indexing uses versioned chunk keys and removes superseded vectors after the new version is verified.

## 8. Decisions still open

- Exact built-in role-to-permission seed matrix, and whether administrators may define custom roles.
- Final catalog of resource permissions and exceptional-access reason/approval policy.
- MySQL server version and verification of composite FK/CHECK behavior in the selected version.
- JWT signing algorithm and managed key/secret provider; the rotation and validation requirements are defined in `ARCHITECTURE.md`.
- Invitation delivery provider, file/object storage, vector provider, embedding model, chunking policy, and deployment topology.
- Retention durations for invitations, sessions, audit events, deleted sources, and AI operational metadata.
- Whether meeting-note history, user email changes, and account recovery require additional tables/workflows.
