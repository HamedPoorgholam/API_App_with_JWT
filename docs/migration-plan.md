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

## 12. Scope Progress Log (Changes & Verification)

Branch: `feature/enterprise-integration-api` (no commits to `main`/`master`; one focused commit + push per scope).
Log maintained for testing accuracy; all verification commands below were executed locally on Windows/Python 3.15.2 unless noted.

- **Scope 0 — Repository Audit and Migration Plan (completed, 2026-12-21, commit `6434171`)**
  - Changes: created `docs/migration-plan.md` with as-is audit, reusable components, risks, target architecture, scope-by-scope strategy.
  - Verification (inspection only; dependencies not installed yet): `git status`, `git branch --show-current`, `git remote -v`, `git log --oneline -5`, `python --version`, `python -m pip show ...`, `python -m django --version`, `git ls-files` check for tracked `db.sqlite3`/`__pycache__`, manual source inspection.

- **Scope 1 — Project Foundation (completed, 2026-12-21, commit `966cf54`)**
  - Changes: `.gitignore`, stopped tracking `db.sqlite3` and `__pycache__/*.pyc`, `requirements.txt` + `pyproject.toml` (Ruff/pytest config, `api/` temporarily excluded until refactor), `.env.example`, env-based `todo_drf/settings.py` (`python-dotenv`, Postgres-ready with SQLite fallback, DRF schema/filter/pagination defaults, SimpleJWT preserved), `Dockerfile` (Python 3.12), `docker-compose.yml` (db/redis/web), `/health/` endpoint, `/api/schema/`, `/api/docs/`.
  - Verification: `python -m pip install -r requirements.txt` OK; `python manage.py check` OK (0 issues); `python manage.py makemigrations --check --dry-run` No changes detected; `python manage.py migrate` OK; `python -m pytest -q` 1 passed; `python manage.py test` 1 passed; `python -m ruff check .` All checks passed.
  - Blocker noted: Docker daemon unavailable (`com.docker.service` stopped); compose not run locally.

- **Scope 2 — Database Models and Migrations (completed, 2026-12-22, commit `6f8020b`)**
  - Changes: new `integrations` app with `Partner`, `Event`, `EventSubscription`, `Delivery` (UUID PKs, JSON payload, hashed API key, encrypted webhook secret, indexes/constraints, unique `(source_partner, idempotency_key)`), `0001_initial` migration, admin registrations, model tests.
  - Verification: `python manage.py makemigrations integrations` created `0001_initial`; `python manage.py check` OK; `python manage.py migrate` OK; `python -m pytest -q` 5 passed; `python -m ruff check integrations` passed; real PostgreSQL 16 temporary cluster (port 55433): `migrate` + `python -m pytest -q` passed.

- **Scope 3 — Authentication and Partner Management (completed, 2026-12-22, commit `21499fd`)**
  - Changes: `PartnerAPIKeyAuthentication` (`X-API-Key`, prefix lookup + SHA-256 hash + constant-time compare), `IsPartnerAuthenticated`, admin-protected Partner CRUD/activate/deactivate/rotate and subscription APIs, credential generation/rotation services, Fernet-derived webhook-secret encryption, SSRF webhook URL validation, preserved SimpleJWT token endpoints (admin-only issuance enforced in `api.views.MyTokenObtainPairSerializer.validate`), tests.
  - Verification: `python -m pytest -q` 18 passed; `python manage.py test` 5 passed; `python manage.py check` OK; `python manage.py makemigrations --check --dry-run` No changes detected; `python -m ruff check .` All checks passed.

- **Scope 4 — Event Ingestion (completed, 2026-12-22, commit `6d9cdc9`)**
  - Changes: `POST /api/v1/events` with partner API-key auth, `Idempotency-Key` header (required, <=255), canonical JSON SHA-256 payload hash, transactional `Event` + `Delivery` creation for active subscriptions, 202 new / 200 identical replay / 409 same key+different payload, `docs/api-examples.md`, API tests.
  - Verification: `python -m pytest -q` 26 passed; `python manage.py test` 5 passed (Django discovery scope differs from pytest); `python manage.py check` OK; `python -m ruff check .` All checks passed.

- **Scope 5 — Webhook Dispatcher and Celery Worker (completed, 2026-12-22, commit `95b0007`)**
  - Changes: `todo_drf/celery.py` + `__init__.py` export, Redis broker/backend, beat schedule for `integrations.recover_stuck_deliveries` (every 60s), worker-safe claim (`select_for_update(skip_locked=True)` + `locked_at` lease / `attempt_count` / `last_attempt_at`), HMAC-SHA256 signatures over `<timestamp>.<body>` (`X-Integration-Timestamp`, `X-Integration-Signature`, event/delivery ID headers), `transaction.on_commit` dispatch after ingestion, SSRF validation on outbound delivery (no redirects), local dev-only mock receiver + standalone `tools/mock_receiver.py` Docker service, tests for claim/signing/HTTP results/recovery/backoff/SSRF.
  - Verification: `python -m pytest -q` 35 passed; `python -m ruff check .` All checks passed; `python manage.py check` OK; `python manage.py makemigrations --check --dry-run` No changes detected; `python manage.py migrate` OK.
  - Adjustment during verification: added `django-celery-beat` then reverted in favor of Celery's built-in `CELERY_BEAT_SCHEDULE` (avoids extra migrations/dependency); Docker beat service uses default scheduler.

- **Scope 6 — Retry and Failure Management (completed, 2026-12-22, commit `bf7bd20`)**
  - Changes: configurable retry policy in settings/`.env.example` (`WEBHOOK_RETRY_BACKOFF_SECONDS=[5,30,120]`, `WEBHOOK_MAX_ATTEMPTS=5`, `WEBHOOK_MAX_RETRY_AFTER_SECONDS=3600`, `DELIVERY_LEASE_SECONDS=300`, `DELIVERY_RECOVERY_BATCH_SIZE=100`), `Retry-After` handling (capped), no auto-retry for ordinary 4xx, `POST /api/v1/deliveries/<uuid:pk>/retry/` admin-only manual retry with row-locked state reset (`integrations/services/retries.py`, `integrations/api/retry_views.py`), secret redaction utility and structured logging of delivery attempts/failures (`integrations/utils/redaction.py`), periodic recovery now also re-dispatches due PENDING/RETRYING deliveries (self-healing after broker outage), broker enqueue failure caught and logged. Added `integrations/tests/test_retries.py`.
  - Verification (current): `python -m pytest -q` 43 passed; `python manage.py test` 5 passed (EXIT=0); `python -m ruff check .` All checks passed; `python manage.py check` OK; `python manage.py makemigrations --check --dry-run` No changes detected.

- **Scope 7 — Querying and Monitoring APIs (completed, 2026-12-22, commit `023c7d4`)**
  - Changes: selector layer (`integrations/selectors/events.py`, `deliveries.py`), `django-filter` FilterSets (`integrations/api/filters.py`), admin-only event list/detail and delivery list/detail endpoints, `GET /api/v1/deliveries/summary/` aggregated status counters (including `due_for_retry`, `avg_attempt_count`, `last_delivery_at`), pagination/ordering, nested deliveries/events in detail responses, `PartnerAPIKeyScheme` OpenAPI auth extension, swagger-safe subscription queryset, `docs/api-examples.md` updates, tests (`integrations/tests/test_monitoring_api.py`).
  - Auth design: `POST /api/v1/events` (and `/api/v1/events/`) uses partner API-key auth; `GET /api/v1/events/` and all monitoring endpoints require admin JWT (`IsAdminUser`), preventing partner data leakage.
  - Verification: `python -m pytest -q` 50 passed; `python manage.py test` 5 passed (EXIT=0); `python -m ruff check .` All checks passed; `python manage.py check` OK; `python manage.py makemigrations --check --dry-run` No changes detected; `python manage.py spectacular --file <temp>/schema.yml` generated successfully (schema paths include `/api/v1/deliveries/`, `/api/v1/deliveries/summary/`, `/api/v1/events/`, `/api/v1/events/{id}/`).
  - Known schema warnings (deferred to Scope 9 cleanup): legacy `api/` views lack serializers (`--validate` reports 24 errors from those 3 legacy views); duplicate `/api/v1/events` and `/api/v1/events/` operationId collisions; both resolved when legacy Todo code is removed/normalized in Scope 9.

- **Scope 8 — Testing and Quality Assurance (completed, 2026-12-22)**
  - Changes: added DNS resolution validation to `validate_webhook_url` (blocks hostnames resolving to private/loopback/link-local/reserved IP ranges and unresolvable hosts; closes DNS-based SSRF gap), deterministic test DNS fixture (`integrations/tests/conftest.py`), `integration` pytest marker (`pyproject.toml`), security utility tests (`integrations/tests/test_security_utils.py`: SSRF/IP/scheme/HTTPS/DNS, HMAC tampering, API-key hashing, Fernet secret encryption), resilience/concurrency tests (`integrations/tests/test_delivery_resilience.py`: retry exhaustion, Retry-After cap, DNS SSRF before HTTP call, expired lease recovery + claim, IntegrityError race replay/conflict), end-to-end & real-concurrency PostgreSQL tests (`integrations/tests/test_postgres_integration.py`).
  - Verification (SQLite default): `python -m pytest -q` 78 passed, 1 skipped (Postgres-only concurrency test); `python manage.py test` 5 passed (EXIT=0); `python -m ruff check .` All checks passed; `python manage.py check` OK; `python manage.py makemigrations --check --dry-run` No changes detected.
  - Verification (real PostgreSQL 16 temp cluster on 127.0.0.1:55433 with `DB_ENGINE=django.db.backends.postgresql`): `python manage.py migrate` OK; `python manage.py makemigrations --check --dry-run` No changes detected; `python -m pytest -q` 79 passed (0 skipped); `python -m pytest -v -m integration` 2 passed, including 4-thread concurrent idempotent ingestion (`created=True` once, 3 replays, 1 Event row). Temp cluster stopped afterwards.
  - Residual SSRF note: DNS validation happens immediately before the outbound POST; DNS rebinding between validation and connection remains a theoretical risk (documented for future pinned-IP transport hardening).

## 13. Next Scope

**Scope 9 — Documentation and Finalization**: README + architecture + schema + API examples + migration plan updates, GitHub Actions (ruff, Django checks, migration checks, tests on Postgres), end-to-end demo, removal of obsolete Todo code after verification, final security/repo review.




