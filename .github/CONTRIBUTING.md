# aBOS PE Engine - Contributing Guide

## Development Workflow

### Branch Naming Convention

```
feature/description   # New features
fix/description       # Bug fixes
hotfix/description    # Emergency production fixes
refactor/description  # Code refactoring
docs/description      # Documentation updates
chore/description     # Maintenance tasks
```

### Commit Message Convention

Follow [Conventional Commits](https://www.conventionalcommits.org/):

```
type(scope): description

[optional body]

[optional footer]
```

**Types:**
- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation changes
- `style`: Code style changes (formatting, semicolons)
- `refactor`: Code refactoring
- `test`: Adding/updating tests
- `chore`: Maintenance tasks
- `ci`: CI/CD changes

**Examples:**
```
feat(cephly): add deal intake endpoint
fix(callum): resolve audio buffer overflow
docs(readme): update installation instructions
ci(workflow): add matrix build for Python services
```

---

## Deployment Environments

### Development (`develop` branch)

| Property | Value |
|----------|-------|
| Branch | `develop` |
| Trigger | Push to `develop` |
| Auto-deploy | Yes |
| URL | `https://dev.abos.example.com` |
| Database | Dev PostgreSQL instance |
| Monitoring | Basic health checks |

**Purpose:** Feature integration testing, early validation

---

### Staging (`main`/`master` branch)

| Property | Value |
|----------|-------|
| Branch | `main` or `master` |
| Trigger | Push to main/master |
| Auto-deploy | Yes |
| URL | `https://staging.abos.example.com` |
| Database | Staging PostgreSQL (production-like) |
| Monitoring | Full observability stack |

**Purpose:** Pre-production validation, UAT, performance testing

---

### Production (Releases)

| Property | Value |
|----------|-------|
| Trigger | GitHub Release published |
| Auto-deploy | Manual approval required |
| URL | `https://abos.example.com` |
| Database | Production PostgreSQL with replicas |
| Monitoring | Full observability + alerts + on-call |

**Purpose:** Live production environment

---

## CI/CD Pipeline

### Pipeline Stages

```
┌─────────────────────────────────────────────────────────────────┐
│                        CI/CD Pipeline                             │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐  │
│  │  changes │───▶│   lint   │───▶│  test    │───▶│  build   │  │
│  └──────────┘    └──────────┘    └──────────┘    └──────────┘  │
│                                                                  │
│  ┌──────────┐    ┌──────────┐                                    │
│  │ security │    │integration│                                   │
│  │   scan   │    │   tests   │                                   │
│  └──────────┘    └──────────┘                                    │
│                                                                  │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐                   │
│  │  docker  │───▶│  deploy  │───▶│  notify  │                   │
│  │  build   │    │  dev/stg │    │  slack   │                   │
│  └──────────┘    └──────────┘    └──────────┘                   │
│                                                                  │
│  Production: Manual release trigger                              │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### Required Checks by Service

#### Python Services (callum-voice-backend, cephly-temporal, vate-scraper)
- Black (formatting)
- flake8 (linting)
- mypy (type checking)
- pytest (unit tests)
- pytest-cov (coverage, minimum 80%)

#### Node.js Services (command-center, voltagent-service)
- ESLint
- TypeScript type checking
- npm test (unit tests)
- Build (Next.js/TypeScript)

#### Shared Python Models
- Package build check
- twine check

---

## Local Development

### Prerequisites

- Python 3.11+
- Node.js 20+
- Docker & Docker Compose
- PostgreSQL 16+ (with pgvector)
- Redis 7+

### Quick Start

```bash
# Clone repository
git clone https://github.com/your-org/abos-pe-engine.git
cd abos-pe-engine

# Start infrastructure
docker-compose up -d postgres redis temporal

# Install Python dependencies
cd services/cephly-temporal/backend
python -m venv venv
source venv/bin/activate  # or `.\venv\Scripts\activate` on Windows
pip install -r requirements.txt

# Install shared models
pip install -e ../../packages/shared-python-models

# Run service
uvicorn app.main:app --reload

# In another terminal for frontend
cd apps/command-center
npm install
npm run dev
```

### Running Tests

```bash
# Python tests
pytest services/cephly-temporal/backend/tests -v --cov

# Node.js tests
cd apps/command-center
npm test
```

---

## Secrets Management

### GitHub Secrets (Repository > Settings > Secrets)

| Secret | Description | Environment |
|--------|-------------|-------------|
| `CONTAINER_REGISTRY` | Container registry URL | All |
| `REGISTRY_USERNAME` | Registry username | All |
| `REGISTRY_PASSWORD` | Registry password | All |
| `SLACK_WEBHOOK_URL` | Slack webhook for notifications | All |
| `ANTHROPIC_API_KEY` | Anthropic API key | Production |
| `OPENAI_API_KEY` | OpenAI API key | Production |
| `DOCUSIGN_API_KEY` | DocuSign API key | Production |
| `DATABASE_URL` | PostgreSQL connection string | Per-env |
| `REDIS_URL` | Redis connection string | Per-env |
| `TEMPORAL_ADDRESS` | Temporal server address | Per-env |

### Environment Variables

Configure in GitHub Settings > Environments:

#### Development Environment
- `ENV=development`
- Development database URLs
- Test API keys

#### Staging Environment
- `ENV=staging`
- Staging database URLs
- Test API keys

#### Production Environment
- `ENV=production`
- Production database URLs
- Production API keys
- Enable protection rules (required reviewers)

---

## Troubleshooting

### Common CI Issues

1. **pip install fails**: Check `requirements.txt` for platform-specific dependencies
2. **npm ci fails**: Delete `package-lock.json` and regenerate
3. **Docker build fails**: Ensure Dockerfile paths are correct relative to context
4. **Tests timeout**: Increase timeout or mock external services

### Getting Help

1. Check GitHub Actions logs for detailed error messages
2. Review the [CAPABILITY_REPORT.md](../CAPABILITY_REPORT.md) for system overview
3. Create an issue with the `ci-failure` label

---

## Release Process

1. **Create Release Branch** (optional)
   ```bash
   git checkout -b release/v1.2.0 main
   ```

2. **Update Version Numbers**
   - `packages/shared-python-models/setup.py`
   - `apps/command-center/package.json`
   - Any service-specific version files

3. **Create Pull Request**
   - Target `main` branch
   - Include CHANGELOG updates
   - Get required approvals

4. **Merge and Tag**
   ```bash
   git checkout main
   git merge release/v1.2.0
   git tag -a v1.2.0 -m "Release v1.2.0"
   git push origin main --tags
   ```

5. **Create GitHub Release**
   - Go to Releases > Draft new release
   - Select tag `v1.2.0`
   - Fill in release notes
   - Publish release

6. **Production Deployment**
   - CI/CD automatically triggers on release
   - Monitor deployment progress
   - Verify production health checks