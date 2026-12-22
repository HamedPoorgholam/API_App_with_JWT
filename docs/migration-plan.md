# Migration Plan: API_App_with_JWT -> Enterprise Integration API

## 1. Audit Summary (Scope 0)

- **Audit date:** 2026-12-21
- **Repository:** https://github.com/HamedPoorgholam/API_App_with_JWT
- **Local branch at audit:** `master` (tracking `origin/master`)
- **Latest commits at audit:** `6f68c33 Update README.md`, `641aabd`, `fd32d80`, `aab13ce`, `75398a6`
- **Working tree at audit:** clean (no uncommitted changes)
- **Remote:** `origin` (fetch/push) `https://github.com/HamedPoorgholam/API_App_with_JWT.git`
- **Local Python available:** Python 3.15.2 (`python` / `py`) on Windows (`win32`)
- **Django/DRF installed in current environment:** not installed (confirmed via `python -m pip show` and `python -m django --version`)
- **Existing tests:** `api/tests.py` exists but contains only the Django test stub (`from django.test import TestCase` / `# Create your tests here.`). No runnable test cases were added by the original project.
- **Test execution attempt:** not executed in this environment because Django and project dependencies are not installed. Test execution will be established in Scope 1 after dependencies and environment are configured.

## 2. Current Repository Structure

Top-level:
- `manage.py` - Django management entry point (`DJANGO_SETTINGS_MODULE=todo_drf.settings`)
- `README.md` - Todo API README (screenshots + feature description)
- `db.sqlite3` - committed SQLite database (should not remain tracked in final project)
- `screenshots/` - README screenshots
- `api/` - main Django app
- `todo_drf/` - Django project package
- `__pycache__/` directories and `.pyc` files are tracked in git (repository hygiene issue)

`api/` app contents:
- `models.py` - `Task` model
- `views.py` - JWT token view, task generic views, registration endpoint, unused viewset and commented legacy code
- `serializers.py` - `TaskSerializer`, `UserSerializer`
- `permisions.py` - custom permissions (typo in filename; `IsSuperUserOrReadOnly`, `IsUserTask`)
- `signals.py` - creates DRF authtoken on user creation
- `urls.py` - task endpoints, JWT endpoints, registration, DRF auth, viewset router
- `admin.py` - registers `Task`
- `tests.py` - empty stub
- `migrations/` - two Task migrations + tracked migration `__pycache__`

`todo_drf/` project contents:
- `settings.py` - hardcoded secret key, DEBUG=True, SQLite, DRF/simplejwt/authtoken config
- `urls.py` - admin + include `api.urls`
- `asgi.py`, `wsgi.py`

## 3. Current Architecture (As-Is)

### Runtime / framework
- Django project (`todo_drf`) with a single app (`api`).
- Django REST Framework for API views/serialization.
- SimpleJWT installed/configured for JWT token obtain/refresh.
- DRF TokenAuthentication also configured.
- SessionAuthentication also enabled globally.
- SQLite database (`db.sqlite3`) committed to repository.

### Domain model
- Single model: `Task(user, title, description, completed, create)`.
- `Task.user` is nullable and optional; ownership is not enforced at creation time.
- Ordering is by `completed` only.

### API surface (current)
- `GET/POST /task-list/` - `TaskList` (`ListCreateAPIView`), token/session auth, `IsSuperUserOrReadOnly`.
- `GET/PUT/PATCH/DELETE /task-detail/<int:pk>` - `TaskDetail` (`RetrieveUpdateDestroyAPIView`), token/session auth, `IsUserTask`.
- `POST /register/` - function-based registration endpoint; returns token key from DRF authtoken.
- `POST /api/token/` - SimpleJWT obtain pair (`MyTokenObtainPairView`) with custom claim `username`; currently restricted to admin users (`IsAdminUser`) and uses Token/Session auth classes.
- `POST /api/token/refresh/` - SimpleJWT refresh.
- `/api-auth/` - DRF browsable auth login.
- `/viewset...` - `TaskViewset` registered via DRF router (list/create/retrieve only, no permissions declared on viewset).

### Authentication / permissions (current)
- Global DRF default permission: `IsAuthenticatedOrReadOnly`.
- Global DRF authentication classes include TokenAuthentication, SessionAuthentication, JWTAuthentication.
- Custom permission `IsSuperUserOrReadOnly`: safe methods allowed; writes require superuser.
- Custom permission `IsUserTask`: safe methods allowed; writes require object owner (`obj.user == request.user`).
- JWT obtain view is admin-only (unusual for a typical JWT login flow, but it exists and must be treated carefully during migration).
- Registration endpoint creates a DRF Token via `post_save` signal.

### Observed issues / risks
- No dependency manifest (`requirements.txt` / `pyproject.toml`).
- No `.gitignore`; `db.sqlite3` and `__pycache__`/`.pyc` files are tracked.
- Hardcoded `SECRET_KEY` and `DEBUG=True` in settings.
- SQLite only; no PostgreSQL configuration.
- No Docker/Docker Compose.
- No CI workflow.
- No API schema/docs (drf-spectacular not present).
- No pagination/filtering configuration.
- No environment-variable based configuration.
- `views.Registraion` has typo, does not validate error responses properly (returns `data` even on invalid serializer), and exposes DRF token behavior tied to Todo app.
- `UserSerializer` exposes password without write-only/hash handling (security risk) and does not set password using `create_user`.
- `TaskViewset` is exposed but lacks explicit permissions/auth design and duplicates Task functionality.
- `permisions.py` filename misspelled; imports include unused modules.
- Mixed/legacy commented code in views and urls.
- No production-ready logging/error handling.

## 4. Reusable Components (Preserve / Evolve)

These components are valuable and should be preserved or evolved rather than replaced:

1. **Django + DRF project foundation**
   - `manage.py`, project package structure, app loading, DRF integration.
   - Reuse as the base for the modular monolith.

2. **SimpleJWT integration (existing JWT functionality)**
   - `rest_framework_simplejwt` in settings and URLs.
   - `MyTokenObtainPairSerializer` custom claim (`username`) can be preserved for admin/user JWT auth.
   - `TokenRefreshView` can be preserved.
   - Decision: keep JWT for administrative/user authentication; do not use JWT as partner API key auth.

3. **Custom permission pattern**
   - `IsSuperUserOrReadOnly` and `IsUserTask` demonstrate custom DRF permission classes.
   - Reuse the pattern/style, but replace/extend with clearly named permissions for partner/admin operations.
   - Fix filename typo by introducing properly named permission modules and migrating imports.

4. **DRF generic view patterns and serializer patterns**
   - Existing generic class-based views are a good base style for CRUD endpoints.

5. **Signal-based extension point**
   - `api.signals` / `AppConfig.ready()` works; can be reused only if needed. For integration domain, prefer explicit service-layer logic for credentials/deliveries.

## 5. Obsolete / To-Be-Replaced Components

The following are Todo-domain artifacts that will be removed or replaced once the new integration domain is in place:

- `Task` model and its migrations (replaced by Partner/Event/EventSubscription/Delivery models).
- Task serializers/views/URLs/viewset and task admin registration.
- Registration endpoint that creates DRF auth tokens for Todo users (replace with explicit admin/partner management flows as needed).
- `api/templates/api/task_list.html` (unused template artifact).
- `db.sqlite3` tracked file (must be removed from version control; local generated DBs ignored).
- Tracked `__pycache__` / `.pyc` files.
- README screenshots/content describing Todo app (replace with Enterprise Integration API docs).
- Commented-out legacy code blocks in views/urls.

Removal will be staged: do not delete still-used components until replacement is implemented and verified.

## 6. Target Architecture (To-Be)

### Project shape
- Keep Django/DRF modular monolith.
- Rename/evolve project from `todo_drf` to an integration-oriented config (or keep package name stable if renaming risks breakage; prefer stable internal package with clear external naming). Final decision: keep Django project package manageable but present the product as **Enterprise Integration API**; introduce a dedicated app `integrations` for domain logic and keep `api` only as transitional compatibility during migration if needed.
- Preferred final app layout:
  - `integrations/models.py` (or `models/` package)
  - `integrations/api/` (serializers, views, urls, permissions, auth)
  - `integrations/services/` (business logic: partner credentials, event ingestion, delivery dispatch)
  - `integrations/selectors/` (query/listing logic)
  - `integrations/tasks/` (Celery tasks)
  - `integrations/utils/` (HMAC, signing, URL validation, hashing)
  - `integrations/tests/`

### Target domain models
- `Partner`: external system; name, slug/identifier, webhook_url, api_key_hash, encrypted webhook_secret, is_active, timestamps.
- `Event`: source partner, event_type, payload (JSON), idempotency_key, payload_hash, created_at; uniqueness scoped by source partner + idempotency key.
- `EventSubscription`: destination partner, event_type, is_active, unique(destination_partner, event_type).
- `Delivery`: event, destination partner, status, attempt_count, next_retry_at, locked_at/processing lease, last_http_status, last_error, timestamps.

### Target API capabilities
- Admin/JWT-protected partner management and subscription management.
- Partner API-key authenticated event ingestion (`POST /api/v1/events`).
- Delivery/event query APIs with filtering/pagination/ordering.
- Manual retry endpoint for eligible deliveries.
- Health endpoint.

### Reliability / security
- Idempotency with payload-hash conflict detection (409 on same key/different payload).
- Transactional event + delivery creation.
- Celery + Redis for background delivery.
- HMAC-SHA256 webhook signatures.
- Secure secret handling (hashed API keys, encrypted webhook secrets, env vars).
- SSRF-safe webhook URL validation.
- Retry/backoff with Retry-After support; no auto-retry for ordinary 4xx.

## 7. Scope-by-Scope Migration Strategy

### Scope 0 - Repository Audit and Migration Plan (this scope)
- Inspect codebase and git state.
- Document current architecture, risks, reusable components.
- Create `docs/migration-plan.md`.
- No application rewrites.

### Scope 1 - Project Foundation
- Add `.gitignore` and stop tracking generated artifacts (`db.sqlite3`, `__pycache__`, `.pyc`).
- Add dependency manifest (`requirements.txt` or `pyproject.toml`) and lock/pin strategy.
- Add environment-variable configuration (`.env.example`, settings reading from env).
- Configure PostgreSQL settings (with safe local defaults for dev/test where appropriate).
- Add Dockerfile + docker-compose for app/db/redis.
- Add Ruff config.
- Add health endpoint.
- Preserve existing JWT/auth components while restructuring settings.
- Ensure project runs locally.

### Scope 2 - Database Models and Migrations
- Create `integrations` app and domain models.
- Add constraints/indexes/UUIDs/JSON fields.
- Generate migrations and verify against PostgreSQL.
- Keep old Task model only temporarily if needed; plan removal after new endpoints replace it.

### Scope 3 - Authentication and Partner Management
- Preserve JWT for admin users.
- Add partner API key auth (hashed key lookup, constant-time verification where appropriate).
- Add partner CRUD + activation + credential rotation endpoints.
- Add subscription management endpoints.
- Add permissions and tests.

### Scope 4 - Event Ingestion
- Implement `POST /api/v1/events` with API key auth.
- Validate payload/event type; enforce idempotency and payload hash checks.
- Transactionally create event + deliveries for active subscriptions.
- Return 202 for accepted events; 200/202 for identical replay as designed and documented; 409 for conflicting idempotency key.
- Add docs/tests.

### Scope 5 - Webhook Dispatcher and Celery Worker
- Configure Celery/Redis.
- Implement delivery task, safe claim/lease, HMAC signing, HTTP delivery.
- Persist results; recover stuck deliveries.
- Add local mock webhook receiver for dev/tests.
- Add docs/tests.

### Scope 6 - Retry and Failure Management
- Add configurable backoff and retry policy.
- Handle network errors/timeouts/429/5xx/Retry-After.
- No auto-retry for ordinary 4xx.
- Manual retry endpoint.
- Improve logging/error tracking.

### Scope 7 - Querying and Monitoring APIs
- Event/delivery list/detail endpoints.
- Filtering/pagination/ordering.
- Delivery summaries/status views.

### Scope 8 - Testing and Quality Assurance
- Expand test suite (unit/API/integration) with real PostgreSQL in integration tests.
- Cover auth, idempotency, delivery, retries, HMAC, SSRF protections, concurrency/recovery.
- Run full checks.

### Scope 9 - Documentation and Finalization
- README + architecture + schema + API examples + migration plan updates.
- GitHub Actions (ruff, Django checks, migration checks, tests).
- End-to-end demo.
- Remove obsolete Todo code after replacement verified.
- Final security/repo review.

## 8. Key Architectural Decisions (Initial)

- **Keep Django/DRF:** required; existing code already uses them.
- **Modular monolith:** single deployable service with clear internal boundaries.
- **JWT preserved for admin/user auth:** reuse existing SimpleJWT setup; adjust exposure/permissions safely.
- **API key auth for partners:** separate auth mechanism for machine-to-machine ingestion.
- **No plaintext secrets:** API keys hashed; webhook secrets encrypted at rest.
- **PostgreSQL as primary DB:** required final target; SQLite only as legacy starting point.
- **Celery + Redis:** background delivery and retry scheduling.
- **At-least-once delivery semantics:** documented; idempotent receivers recommended.
- **SSRF protection:** explicit URL validation policy for webhook destinations.
- **Small safe commits per scope:** each scope gets verification, commit, push.

## 9. Risks / Blockers Identified

- **No dependency manifest / no installed Django in environment:** Scope 1 must establish reproducible install/run path.
- **Python 3.15 local runtime:** may be ahead of some dependency support; Scope 1 will select/confirm a compatible Python version (target 3.12 per instructions where compatible).
- **Tracked generated files (`db.sqlite3`, `__pycache__`):** must be cleaned from version control carefully without destroying local user work.
- **Secret in settings:** must be moved to env-based config.
- **Current JWT obtain endpoint is admin-only:** needs product decision during migration (keep admin-only or allow non-admin user auth for admin flows). Default plan: preserve JWT for administrative users and document behavior.
- **No tests currently:** quality baseline must be built from scratch.

## 10. Scope 0 Verification

Executed (inspection only):
- `git status`
- `git branch --show-current` / `git remote -v` / `git log --oneline -5`
- Repository file inspection (`README.md`, settings, models, views, serializers, permissions, urls, signals, tests, migrations)
- `python --version` / `py --version`
- `python -m pip show django djangorestframework djangorestframework-simplejwt`
- `python -m django --version`
- `git ls-files` check for tracked `db.sqlite3`/`__pycache__`

Not executed:
- Django test suite / migrations / server run (dependencies not installed in this environment yet).

## 11. Next Scope

**Scope 1 - Project Foundation**: add ignore rules and dependency/config baseline, move settings to env vars, configure PostgreSQL/Docker/Ruff/health endpoint, and make the project runnable locally while preserving reusable JWT/auth components.




