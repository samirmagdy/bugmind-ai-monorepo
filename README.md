# BugMind AI 🚀

[![CI](https://github.com/samirmagdy/bugmind-ai-monorepo/actions/workflows/ci.yml/badge.svg)](https://github.com/samirmagdy/bugmind-ai-monorepo/actions/workflows/ci.yml)
[![Release](https://github.com/samirmagdy/bugmind-ai-monorepo/actions/workflows/release.yml/badge.svg)](https://github.com/samirmagdy/bugmind-ai-monorepo/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Version](https://img.shields.io/github/v/release/samirmagdy/bugmind-ai-monorepo)](https://github.com/samirmagdy/bugmind-ai-monorepo/releases)

**AI-Powered Jira & Xray QA Orchestration Platform**

BugMind AI is a production-grade SaaS platform for generating, reviewing, syncing, auditing, and managing test and bug intelligence directly from your Jira & Xray workflows. It combines a Chrome extension with a FastAPI backend and OpenRouter AI to automate the full QA lifecycle — from single story bug generation to bulk Epic test suites, BRD coverage analysis, and Xray publishing.

---

## 📁 System Architecture

- **Backend**: FastAPI, PostgreSQL, SQLAlchemy, Redis.
- **Extension**: React, TypeScript, TailwindCSS, Vite (Manifest V3).
- **AI**: OpenRouter integration with structured JSON output.
- **Billing**: Stripe Subscription logic included.

## 🚀 Getting Started

### 1. Backend Setup (Docker)
1. Copy `.env.example` to `.env` and fill in your keys:
   - `OPENROUTER_API_KEY`
   - `OPENROUTER_MODEL` if you want to override the default model
   - `STRIPE_SECRET_KEY`
   - `ENCRYPTION_KEY`
2. Run the stack:
   ```bash
   docker-compose up --build
   ```
The API will be available at `http://localhost:8000`.

### 1.1 Backend Deploy on Render
This repo now includes a Render Blueprint at [render.yaml](./render.yaml) for the backend.

What it provisions:
- one Python web service for FastAPI
- one managed PostgreSQL database
- one Render Key Value/Redis-compatible service

How to deploy:
1. Push the repo to GitHub/GitLab.
2. In Render, choose `New > Blueprint`.
3. Select this repository.
4. Render will detect `render.yaml` and propose:
   - `bugmind-backend`
   - `bugmind-db`
5. Fill in the prompted secret env vars (the `DATABASE_URL` is automatically linked):
   - `ENVIRONMENT`
   - `LOG_LEVEL`
   - `SECRET_KEY`
   - `ENCRYPTION_KEY`
   - `OPENROUTER_API_KEY`
   - `OPENROUTER_MODEL` if you want a non-default model
   - `CORS_ORIGINS`
   - `ALLOWED_HOSTS`
   - `STRIPE_SECRET_KEY`
   - `STRIPE_WEBHOOK_SECRET`
   - `STRIPE_PRO_PRICE_ID`
   - `STRIPE_BILLING_SUCCESS_URL`
   - `STRIPE_BILLING_CANCEL_URL`
   - `STRIPE_CUSTOMER_PORTAL_RETURN_URL`
6. Deploy the Blueprint.

Recommended Render setting:
- turn off Render's repository auto-deploy if you plan to deploy only through GitHub Actions, otherwise every push to `main` can trigger a second duplicate deploy.

Deployment behavior:
- Render runs the service from `backend/`
- migrations run through Alembic in `start_render.sh` before the web server starts
- the app binds to Render’s `PORT` environment variable
- health checks use `/health`

Important:
- Alembic is now configured to use `DATABASE_URL` from the environment, provided automatically by the Render Blueprint.
- The system now uses Render's managed Postgres. The Blueprint pins the backend and database to the same Render region so Render's internal database hostname resolves correctly.
- If Render still logs `failed to resolve host 'dpg-...-a'`, set `DATABASE_EXTERNAL_URL` in the Render service environment to the database's official External Database URL. The startup script uses that value only when the internal hostname cannot resolve and forces `sslmode=require` for Render Postgres.
- `/health` verifies database connectivity and is suitable for Render health checks.
- In production, set `CORS_ORIGINS` to your real extension/web origins and `ALLOWED_HOSTS` to your Render hostname(s).
- If you do not use Stripe yet, you can leave the Stripe variables unset until you enable billing flows. For production billing, use Stripe live-mode values: `sk_live_...`, `whsec_...`, and a live `price_...` recurring Price ID.

### 1.2 GitHub Actions -> Render
The repo now includes a deployment workflow at `.github/workflows/render-deploy.yml`.

What it does:
- waits for the main `CI` workflow to pass on `main`
- triggers Render through a deploy hook
- also supports manual deploys through `workflow_dispatch`

Required GitHub repository secret:
- `RENDER_DEPLOY_HOOK_URL`

How to get it:
1. Open your Render web service
2. Go to `Settings > Deploy Hook`
3. Create a deploy hook for the backend service
4. Add that URL to GitHub as the `RENDER_DEPLOY_HOOK_URL` repository secret

Recommended deployment flow:
1. Push to a branch
2. Open a PR
3. Let `CI` pass
4. Merge to `main`
5. GitHub Actions triggers the Render deploy hook

If you keep Render's own repo auto-deploy enabled, GitHub Actions will still work, but you may get duplicate deployments.

### 2. Extension Setup
1. Navigate to the `extension` folder.
2. Install dependencies (requires Node.js):
   ```bash
   npm install
   ```
3. Build the extension:
   ```bash
   npm run build
   ```
4. Load the extension in Chrome:
   - Go to `chrome://extensions/`
   - Enable "Developer mode"
   - Click "Load unpacked"
   - Select the `extension/dist` folder (after build).

## 🧠 Features

**Bug & Test Generation**
- **Auto-Detection**: Scrapes Jira Cloud & Server/DC issues automatically from the active page.
- **Bug Generation**: AI-generated bug reports with structured fields, severity, and reproduction steps.
- **Test Case Generation**: Selectable test categories (Positive, Negative, Boundary, Regression).
- **Duplicate Detection**: Deterministic pre-publish duplicate check — no AI dependency.
- **Xray Publishing**: Publish test cases to Xray Cloud and Xray Server/DC (Raven API), including manual steps, issue links, and repository folders.
- **Direct Submission**: Create bug tickets in Jira Cloud or Server/DC with one click, with field mapping and idempotency.

**Bulk & Epic Workflows**
- **Bulk Epic Screen**: Fetch all child stories from an Epic and process them in batch.
- **Epic Test Generation Job**: Background AI test generation across all stories in an Epic.
- **Cross-Story Risk Audit**: Identify overlapping risks, missing coverage, and cross-story dependencies.
- **BRD Comparison**: Extract BRD text (DOCX, text PDF, plain text) from Jira attachments and compare against story coverage.
- **Job Dashboard**: Monitor running, completed, and failed background jobs with progress tracking, cancellation, retry, and resume.

**Workspace & Collaboration**
- **Team Workspaces**: Workspace membership, roles, shared Jira/Xray connections, and workspace switching.
- **Templates**: Create, update, and delete workspace-level QA templates with project, issue type, workflow, and default assignment rules.
- **Audit Logs**: Workspace audit-log views and usage tracking.

**Platform**
- **Self-Healing**: AI output validation and API retry logic with rate-limit handling.
- **Activity & Analytics Events**: Server-backed activity history and product analytics events for workflow drop-off and CTA measurement.
- **Usage Tracking**: SaaS-ready with Stripe subscription enforcement hooks.
- **Security**: PII redaction before AI processing, encrypted credential storage, production CORS/ALLOWED_HOSTS enforcement.

## ⚙️ Development

### Production Readiness Checks

Before shipping changes:

Use Node.js 24 and Python 3.12 to match [CI](.github/workflows/ci.yml). Run each block from the repository root.

```bash
(
  cd extension &&
  npm ci &&
  npm run lint &&
  npm run build
)
```

```bash
(
  cd backend &&
  python3.12 -m venv .venv &&
  .venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt &&
  .venv/bin/python -m pytest --tb=short -q
)
```

For the backend migration and application import checks, follow the `backend-check` job in [CI](.github/workflows/ci.yml), including its local SQLite configuration.

For production deployments, set real `SECRET_KEY`, `ENCRYPTION_KEY`, `DATABASE_URL`, `EXTENSION_ORIGINS`, and `ALLOWED_HOSTS`. The API intentionally aborts startup when required security keys or database tables are missing.

- **Release Management**: This project uses [standard-version](https://github.com/conventional-changelog/standard-version) for automated versioning.
  - Patch: `npm run release`
  - Minor: `npm run release:minor`
  - Major: `npm run release:major`
- **CI/CD**: GitHub Actions validate every PR, trigger Render deployments for `main`, and automate releases on tag pushes.

## Contributing

Try changes against a Jira sandbox or a test project. Check generated bug reports or test cases before publishing them to Jira or Xray.

- [Open an issue](https://github.com/samirmagdy/bugmind-ai-monorepo/issues/new) with the BugMind AI version or commit, Jira deployment type (Cloud or Server/Data Center), workflow, reproduction steps, and expected and actual results. Use sample data and remove credentials and customer information from logs and screenshots.
- For a pull request, link the issue when one exists, describe the behavior that changed, and report which development checks passed. Include a screenshot for visible extension changes or a regression test for a reproducible bug.

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
