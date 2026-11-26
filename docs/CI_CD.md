# CI/CD — Staging & Production on FastAPI Cloud

GitHub Actions tests every change, runs database migrations, then deploys with
`fastapi deploy`. FastAPI Cloud's own GitHub auto-deploy should stay **off** for
these apps, so every release goes through CI first.

## Flow

```
feature/* ──PR──▶ staging ──PR──▶ main
   │                 │               │
   CI only        CI → migrate →  CI → approval → migrate →
                  deploy STAGING  deploy PRODUCTION
```

| Trigger | Workflow | What happens |
|---|---|---|
| PR into `staging`/`main`, push to any other branch | `ci.yml` | Ruff (syntax/undefined names), compile check, single Alembic head check, `alembic upgrade head` on a fresh Postgres 16, pytest, boot check with `fastapi run` |
| Push to `staging` | `deploy-staging.yml` → `_deploy.yml` | CI → `alembic upgrade head` on the staging DB → `fastapi deploy` → smoke test |
| Push to `main` | `deploy-production.yml` → `_deploy.yml` | CI → **wait for approval** → migrate production DB → `fastapi deploy` → smoke test |

Both deploy workflows also have a manual **Run workflow** button.

`fastapi deploy` waits for the build and rollout, and the job fails if either
fails. If a deployment fails, FastAPI Cloud keeps the last good one serving.
The smoke test checks `GET /health` and checks that `GET /api/v1/status`
reports `"database": "ok"`. It retries for up to ~100 seconds because apps
scale to zero and may need a cold start.

## Project files FastAPI Cloud uses

- `requirements.txt` lists dependencies. `fastapi[standard]` includes the FastAPI Cloud CLI.
  (If you add a `pyproject.toml` later, FastAPI Cloud reads dependencies from it
  instead, so move them there.)
- `.python-version` pins Python 3.12.
- The app entrypoint `app/main.py` is auto-detected, so no extra config is needed.
- `.fastapicloudignore` keeps tests, docs, images and CI files out of the upload.
  It adds to `.gitignore`. `.env` files are never uploaded.

## One-time setup

### 1. Create the `staging` branch
```bash
git checkout main && git pull
git checkout -b staging && git push -u origin staging
```

### 2. FastAPI Cloud: two apps
```bash
pip install -r requirements.txt
fastapi login
fastapi deploy          # first deploy creates/links the app → use for production
```
Create a second app for staging (deploy once from a separate checkout, or create
it in the dashboard). For **each** app:

1. **Environment variables:** go to Dashboard → App → Environment Variables and add
   everything from `.env.example`. Mark these as **Secret**: `DATABASE_URL`,
   `JWT_SECRET_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `RESEND_API_KEY`,
   `PAYSTACK_SECRET_KEY` and `PAYSTACK_WEBHOOK_SECRET`.
   - Production: `ENVIRONMENT=production`, `DEBUG=false`.
   - Staging: `ENVIRONMENT=staging`, `DEBUG=false`, its **own** database,
     a **different** `JWT_SECRET_KEY` and **Paystack test keys**.
   - CLI alternative: `fastapi cloud env set NAME value --secret`.
2. **Deploy token:** create one with `fastapi cloud tokens create --app-id <id>`
   or in the dashboard (Deploy Tokens).
3. Note the **app ID** and the app's URL.
4. Point the Paystack webhook URL at the new production domain.

> Use a separate Supabase project (or at least a separate database) for staging.
> Never point staging at the production database.

### 3. GitHub → Settings → Environments
Create `staging` and `production`, and add to each:

| Kind | Name | Value |
|---|---|---|
| Secret | `FASTAPI_CLOUD_TOKEN` | that app's deploy token |
| Secret | `FASTAPI_CLOUD_APP_ID` | that app's ID |
| Secret | `DATABASE_URL` | that environment's DB URL, used for migrations. Use the Supabase **pooler** URL, because GitHub runners use IPv4 only |
| Variable | `APP_URL` | that app's public URL |

On **production**:
- Turn on **Required reviewers**. This adds the approval gate.
- Deployment branches → `main` only.

On **staging**: Deployment branches → `staging` only.

### 4. Branch protection
For `main` and `staging`, require a PR and require the **Lint, migrate & test** check.

## Database migrations

FastAPI Cloud has no pre-deploy hook, so the workflow runs `alembic upgrade head`
just before `fastapi deploy`. During a rollout, old and new instances serve
traffic together, so follow the expand → contract pattern:

- **Adding** tables or columns: put them in the same release. The migration runs first,
  and the old code ignores them.
- **Removing or renaming:** first ship code that no longer uses the column. Drop it
  in a **later** release.
- Don't add and drop in the same migration.

## Rollback
Re-run the deploy workflow for a previous commit, or revert on `main`. FastAPI
Cloud's one-click rollback is listed as "coming soon". Migrations are never rolled
back automatically.

## Fix included: Alembic version column
Alembic's default `alembic_version.version_num` is `VARCHAR(32)`, but revisions
`0005_locked_identity_subscription_documents` and `0006_agent_access_and_group_chats`
have longer IDs, so a **fresh** database failed at 0005. `migrations/env.py` now
creates or widens that column to `VARCHAR(255)` before migrating. On a database
that's already wide enough, it does nothing.
