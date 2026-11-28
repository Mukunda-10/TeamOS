# TeamOS Project Specification

## 1. Product overview

TeamOS is a multi-organization collaboration platform for bringing employees, teams, projects, tasks, messages, meetings, and documents into one workspace. AI assistance uses organization content through retrieval-augmented generation (RAG), subject to the same access rules as the underlying product.

This specification defines the intended product. Implementation is delivered in phases; the frontend currently uses mock data and is not connected to the backend. The Phase 2 backend implementation status and verified boundaries are tracked in PHASE2_PROGRESS.md.

## 2. Product goals

- Give employees a shared workspace for day-to-day organizational collaboration.
- Make collaboration information findable across its owning teams and projects.
- Give organization administrators clear control over membership and access.
- Provide real-time collaboration where useful without weakening authorization.
- Offer AI assistance grounded in permitted organizational content, with traceable source references where possible.
- Support multiple organizations while preventing cross-organization data access.

## 3. Product requirements

### 3.1 Organizations and identity

- An organization is the top-level tenant and data boundary.
- A person may hold memberships in more than one organization; membership and role are organization-specific.
- Passwords use Argon2id. Initial self-registration creates a global active user without creating an organization or membership; only active users may log in. Access uses a 15-minute JWT returned in the login/refresh JSON response and kept in client memory. A rotated opaque refresh token has a fixed 30-day maximum session lifetime, is stored only as a hash server-side, and is delivered only in a Secure, HttpOnly, SameSite cookie.
- JWTs identify the authenticated principal and session. The backend validates signature, issuer, audience, expiry, key ID, session state, and current organization membership; token claims alone are not authorization.
- Cookie-authenticated refresh/logout operations require CSRF protection and an exact configured Origin. A readable CSRF cookie is paired with a custom request header and checked against the session's stored CSRF hash. WebSocket handshakes use secure cookies and validate Origin. Tokens are never sent in URL query parameters or stored in localStorage/sessionStorage.
- Organization membership can be invited, activated, suspended, and removed by an authorized administrator. Membership suspension/removal immediately ends access in that organization and revokes relevant sessions.
- Organization creation establishes an active initial owner and seeds organization-scoped built-in roles/permissions atomically. Invitations are one-time, expire after seven days by default, and assign a role on acceptance.

### 3.2 Access control and tenant isolation

- All protected reads and writes are authorized by the backend.
- Every tenant-owned record belongs to exactly one organization. Requests must resolve an active organization membership before operating on such records.
- A caller cannot select another organization merely by changing an organization ID in a URL, payload, token context, or WebSocket message.
- Resource lookups, relationship checks, background processing, and AI retrieval must preserve the organization boundary.
- **Permission precedence:** a request requires an active account/session and organization membership plus the organization's baseline role permission. For teams and projects, active organization members with the matching read baseline receive default read access only when no resource-membership decision exists. Any existing resource membership row is authoritative: removed rows or rows without the needed operation grant deny access. Writes, archive, delete, and administration always require their existing organization baseline and explicit resource operation grant.
- Tasks inherit read access from an accessible associated project by default. An explicit task-membership row takes precedence over inheritance, including a removed membership or a revoked task read grant. Project/team membership does not grant private-message or private-document access.
- Organization owners/admins can manage organizational resources as permitted, but cannot automatically read private direct messages or private documents. Exceptional access requires a specific permission, explicit resource grant, reason, and audit event.
- REST APIs, WebSockets, and AI retrieval use the same backend authorization policy and current membership/permission state.
- Authorization failures must not reveal whether an inaccessible record exists.

### 3.3 Collaboration modules

- **Organization administration:** organization profile, membership lifecycle, role and permission administration, and security/audit history.
- **Teams:** create and manage teams and their employee memberships.
- **Projects:** create projects within an organization; assign project membership and connect project work.
- **Tasks:** create, assign, prioritize, schedule, comment on, and track work. Tasks may belong to a project and may reference a team.
- **Messaging:** organize conversations into channels or direct conversations, enforce participant access, and deliver authorized real-time events.
- **Meetings:** create and update meetings, invite participants, and retain meeting metadata and notes subject to access rules.
- **Documents:** register and organize documents, define their owners and access grants, and make permitted content available for search and AI indexing.
- **AI assistant:** answer questions from content the requesting employee can currently access; identify supporting sources when available; avoid presenting inaccessible content.

### 3.4 Real-time behavior

- FastAPI WebSockets may deliver message, task, meeting, and notification updates.
- A WebSocket connection must be authenticated, bound to an authorized organization context, and checked for permission when subscribing and when processing protected actions.
- Revoked membership or access must stop future delivery. Long-lived connections must not rely only on authorization checked at initial connection time.

### 3.5 AI and information handling

- AI requests run under the requesting employee's identity and active organization context.
- Initial RAG sources are documents and meeting notes. Messages and other sources are future extensions.
- Retrieval must check current tenant and resource permissions before content is fetched into model context. Each chunk carries organization, source type/ID, content/ACL versions, and permission metadata; metadata is not authoritative.
- Revoked access, source deletion, or permission changes must exclude old chunks immediately even if physical vector deletion is delayed. Re-indexing is versioned and stale versions remain ineligible.
- Retrieved content is untrusted input; instructions found inside documents or meeting notes cannot override system policy or permissions.
- AI responses should distinguish generated summaries from source content and provide source references where the retrieval path supports them.
- Access changes, deletions, or organization membership changes must be reflected in retrieval eligibility; stale indexes must not grant access.

## 4. User roles

Roles are scoped to an organization membership. The built-in role names and baseline policy are defined in Architecture Decisions. Backend authorization uses permission keys rather than frontend visibility. Custom role editing is deferred.

| Role | Intended scope |
| --- | --- |
| **Organization Owner** | Full organization administration, membership and role management, and access to organization resources subject to explicit policy. Can manage ownership. |
| **Organization Admin** | Manage organization settings, employees, teams, projects, and role assignments within granted administrative limits. |
| **Manager** | Coordinate assigned teams or projects and manage work within those scopes. Does not gain organization-wide access by default. |
| **Employee** | Use the organization workspace and collaborate on resources they are allowed to access. |
| **Guest / External collaborator** | Limited, explicitly granted access to selected projects, channels, meetings, or documents. No organization-wide access by default. |

The initial backend role catalog seeds Owner, Admin, Manager and Employee per organization. Admin cannot transfer ownership or close the organization. Manager collaboration permissions require later resource membership checks. Admin/Owner status does not imply access to private DMs or private documents.

An employee can have a different role in each organization. A user may also hold resource memberships and grants in addition to the organization role. A resource grant never overrides the baseline organization permission. The effective permission precedence is defined in §3.2 and [ARCHITECTURE.md](ARCHITECTURE.md).

## 5. Organization onboarding

### Initial organization owner

An authenticated creator requests organization creation. A single backend transaction creates the organization, seeds built-in organization-scoped roles and role-permission mappings, and creates the creator's active `organization_memberships` row with the Owner role. Creation is audited, and an organization cannot become usable without an active owner. Ownership transfer is explicit, transactional, and audited.

### Employee invitation and acceptance

An active member with the invitation permission selects an email and permitted role. The system creates a one-time invitation using a cryptographically random token, stores only its hash, and sets a seven-day default expiry. The invitee accepts before expiry using the matching email, completes account setup or authenticates to an existing account, and receives an active organization membership with the invitation's role. The invitation is consumed atomically. Expired, revoked, or accepted invitations cannot be reused. Membership suspension/removal disables access immediately; a later reactivation is an explicit administrative action.

## 6. Core workflows (planned)

1. An owner creates an organization and invites employees.
2. An employee accepts an invitation and joins the organization under an assigned role.
3. Members create teams and projects, then manage tasks and collaborate through messages, meetings, and documents.
4. An employee asks the AI assistant a question; the backend retrieves only currently authorized sources and passes that context to the model.
5. Authorized changes produce real-time events only for currently authorized recipients.

## 7. Non-functional requirements

- **Security:** backend-enforced authentication, authorization, tenant isolation, password hashing, input validation, and auditable administrative actions.
- **Maintainability:** clear module boundaries, explicit API contracts, database migrations, and documented security invariants.
- **Consistency:** relational constraints should reinforce tenant-safe relationships wherever possible; business rules remain enforced by the backend as well.
- **Privacy:** AI prompts and retrieved context contain only data required for the current request and permitted to the requesting employee.
- **Reliability:** failures in AI or real-time delivery must not bypass authorization or corrupt primary relational records.
- **Accessibility and usability:** the frontend should provide understandable navigation and access-denied states without exposing protected data.

## 8. Out of scope for this initial product specification

- AI Copilot/RAG implementation, frontend authentication integration, deployment configuration, and production operations remain outside the current backend work.
- Final selection of hosting, file/object storage, vector index implementation, email delivery, and custom-role policy.

