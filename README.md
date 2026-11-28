# TeamOS

TeamOS is an AI-powered organizational collaboration platform that brings employees, teams, projects, tasks, messages, meetings, and documents into one unified workspace. It is designed for multiple organizations, with strict tenant isolation and backend-enforced authorization.

## Project status

Phase 1 establishes the responsive frontend design system and mock-data workspace pages. Phase 2 has implemented the authentication foundation, organizations/RBAC/invitations, teams, projects/tasks, messaging, meetings/notes, documents, notifications/activity, aggregate analytics, and a cookie-authenticated conversation WebSocket endpoint. Multi-instance WebSocket fan-out, vector-provider and model orchestration, advanced resource-operation permission management, final verification, and frontend API integration remain incomplete. Track verified work in [PHASE2_PROGRESS.md](docs/PHASE2_PROGRESS.md).

## Run the frontend

```bash
npm install
npm run dev
```

Create a production build with `npm run build`.

The frontend uses `VITE_API_BASE_URL` to select the FastAPI origin. If unset, it connects to port 8000 on the same host used to open Vite (for example, `localhost` with `localhost`, or `127.0.0.1` with `127.0.0.1`). The backend's configured CORS origins must include the frontend origin. The refresh token stays in the backend's HttpOnly cookie; the SPA keeps the short-lived access token in memory only.

## Confirmed technology stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, shadcn/ui
- **Backend:** Python, FastAPI, SQLAlchemy, Alembic
- **Database:** MySQL
- **Authentication and authorization:** JWT, Argon2 password hashing, role-based access control (RBAC)
- **Real-time:** FastAPI WebSockets
- **AI:** LangChain, Ollama, retrieval-augmented generation (RAG)

## Product areas

The planned product includes organization and employee administration, teams, projects, tasks, messaging, meetings, documents, and permission-aware AI assistance. See [the project specification](docs/PROJECT_SPEC.md) for requirements and roles, [the architecture](docs/ARCHITECTURE.md) for system boundaries and security rules, and [the database design](docs/DATABASE_DESIGN.md) for the initial relational model.

## Development principles

- Keep modules maintainable and independently understandable.
- Treat organization boundaries as security boundaries and enforce them on the backend.
- Check authorization for every API and WebSocket operation that reads or changes protected data.
- Restrict AI context to content the requesting employee is currently permitted to access.
- Keep infrastructure and technology decisions documented before implementation.

