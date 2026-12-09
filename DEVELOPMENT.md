# Running SkillSharp locally

This guide starts the whole LMS on your own computer with Docker. Nothing here
touches Render, Vercel or AWS, and no real data or real email is involved.

## What starts

`docker compose up` starts six containers. They are the same pieces that will
run on AWS later, so this is also a safe place to learn how they fit together.

| Container | What it is | Stands in for (on AWS) | On your computer |
| --- | --- | --- | --- |
| `postgres` | PostgreSQL 16 database | RDS | `localhost:5433` |
| `redis` | Redis 7 (sessions, rate limits, job queue) | ElastiCache | `localhost:6380` |
| `api` | FastAPI backend. Applies all database migrations when it starts | ECS service | http://localhost:8000/health |
| `worker` | Background jobs (reports, emails) | ECS service | not exposed |
| `email-service` | Node.js email service. Only logs emails by default | Private ECS service | not exposed |
| `web` | Next.js frontend | Vercel | http://localhost:3000 |

## One-time setup (Windows)

1. Install **Docker Desktop** from https://www.docker.com/products/docker-desktop/ and start it.
   Wait until it says "Engine running".
2. Open **Git Bash** in the repository folder and check Docker works:

   ```bash
   docker --version
   docker compose version
   ```

3. Create your local settings file from the example:

   ```bash
   cp .env.example .env
   ```

4. Create two random secrets and paste each into `.env`:

   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

   Run it twice. Put the first value after `JWT_SECRET=` and the second after
   `EMAIL_SERVICE_API_KEY=`. Use new values here, never your production ones.
   `.env` is ignored by Git, so it stays on your computer.

## Start and stop

```bash
docker compose up --build        # first run takes several minutes; leave this window open
```

When the logs settle, check it worked:

- http://localhost:8000/health shows a JSON health status.
- http://localhost:3000 shows the SkillSharp home page.

Stop with `Ctrl+C`, or from another window:

```bash
docker compose down              # stops containers, keeps your local database
docker compose down --volumes    # stops and ERASES the local database and uploaded files
```

The new database starts empty: no users or admin accounts are created for you.

## Running the tests

The backend tests need Postgres and Redis. Start just those two with Docker,
then run the tests from `apps/api` in Git Bash:

```bash
docker compose up -d postgres redis
cd apps/api
python -m venv .venv && source .venv/Scripts/activate     # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt                        # app + test tools
export DATABASE_URL=postgresql://postgres:postgres@localhost:5433/cnc
export MIGRATION_DATABASE_URL=$DATABASE_URL REDIS_URL=redis://localhost:6380/0 ENV=test PYTHONPATH=.
python -m app.db.postgres                                  # apply all migrations
python -m pytest -p tests.shared_fixtures -o asyncio_default_fixture_loop_scope=function -m "not production_data" tests/ --ignore=tests/test_quiz_lms_integration.py
```

The tests add test users and data to that local database. Run
`docker compose down --volumes` afterwards for a clean start.

Frontend and email-service tests:

```bash
cd apps/web && npm ci && npm run lint && npm run typecheck && npm test
cd apps/email-service && npm ci && npm test
```

GitHub runs all of these automatically on every push (`.github/workflows/ci.yml`).

## Database migrations

Migrations are the numbered `.sql` files in `apps/api/migrations/`. Each one runs once; the
`schema_migrations` table records which have run.

- By default (`RUN_MIGRATIONS_ON_STARTUP=true`) the API and worker apply any new migration
  when they start. This is how Render and the local stack work today.
- To run them yourself, as a separate step, from `apps/api`: `python -m app.db.postgres`.
  On AWS this will be a one-off task that runs before each deploy; the app then starts with
  `RUN_MIGRATIONS_ON_STARTUP=false`, only checks that nothing is pending, and does not need
  the schema-owner `MIGRATION_DATABASE_URL`. `/health/ready` reports `migrations_ready`.

## WebSockets

Live exams, the trainer monitor, messaging and live classes open WebSockets straight to the
API (Next.js cannot proxy them). The address comes from `NEXT_PUBLIC_WS_URL`, set when the
web app is built, for example `wss://api.your-domain.com`. Locally you can leave it empty:
the browser uses port 8000 on the same host.

## Common problems

| Message | Fix |
| --- | --- |
| `Set JWT_SECRET in .env` | Step 4 was skipped: fill in `JWT_SECRET` and `EMAIL_SERVICE_API_KEY` in `.env`. |
| `port is already allocated` | Something else uses 3000, 8000, 5433 or 6380. Stop it, or change the left-hand port in `docker-compose.yml`. |
| `Cannot connect to the Docker daemon` / `pipe/docker_engine` | Docker Desktop is not running. Start it and wait for "Engine running". |
| The API keeps restarting | Run `docker compose logs api`. A migration error is shown near the end. |
| The web page loads but data doesn't | Run `docker compose logs web api`, and check http://localhost:8000/health. |
| Changes to code don't show | Rebuild: `docker compose up --build`. |
