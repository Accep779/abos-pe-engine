# Branch Protection Configuration

This document describes the required branch protection rules for the aBOS PE Engine repository.

## Required Branch Protection Rules

### Main/Master Branch (`main` or `master`)

Configure the following protection rules in GitHub Settings > Branches > Branch protection rules:

#### 1. Protect matching branches
- [x] Require a pull request before merging
  - [x] Require approvals: **2** (at least 2 approving reviews)
  - [x] Dismiss stale pull request approvals when new commits are pushed
  - [x] Require review from Code Owners (if `.github/CODEOWNERS` exists)
  - [ ] Require last push approval (optional, recommended for high-security)

#### 2. Require status checks to pass before merging
Required status checks (all must pass):
- `changes` (change detection)
- `shared-python-models` (if Python changes)
- `python-services` (callum-voice-backend, cephly-temporal, vate-scraper)
- `node-services` (command-center, voltagent-service)
- `security-scan`

Optional status checks (may be skipped if no changes):
- `callum-voice-agent`
- `integration-tests`

Settings:
- [x] Require branches to be up to date before merging

#### 3. Require conversation resolution before merging
- [x] Require conversation resolution

#### 4. Require signed commits
- [x] Require signed commits (recommended for security)

#### 5. Require linear history
- [x] Require linear history (keeps commit history clean)

#### 6. Include administrators
- [x] Include administrators (applies rules to admins too)

#### 7. Restrict who can push
- [ ] Do not restrict (or restrict to specific teams/individuals)

---

### Develop Branch

#### 1. Protect matching branches
- [x] Require a pull request before merging
  - [x] Require approvals: **1** (at least 1 approving review)
  - [x] Dismiss stale pull request approvals when new commits are pushed

#### 2. Require status checks to pass before merging
Required status checks:
- `changes`
- `python-services`
- `node-services`
- `security-scan`

#### 3. Require conversation resolution before merging
- [x] Require conversation resolution

---

## How to Configure

### Via GitHub UI

1. Navigate to repository Settings
2. Click "Branches" in the sidebar
3. Click "Add branch protection rule"
4. Enter branch name pattern (e.g., `main`, `develop`)
5. Configure options as described above
6. Click "Create" or "Save changes"

### Via GitHub API

```bash
# Using GitHub CLI (gh)
gh api -X PUT repos/{owner}/{repo}/branches/main/protection \
  -f required_status_checks='{"strict":true,"contexts":["changes","python-services","node-services","security-scan"]}' \
  -f enforce_admins=true \
  -f required_pull_request_reviews='{"dismiss_stale_reviews":true,"require_code_owner_reviews":true,"required_approving_review_count":2}' \
  -F required_linear_history=true \
  -F allow_force_pushes=false \
  -F allow_deletions=false
```

### Via Terraform (Recommended for IaC)

```hcl
resource "github_branch_protection" "main" {
  repository_id    = github_repository.main.id
  pattern          = "main"
  enforce_admins   = true

  required_status_checks {
    strict   = true
    contexts = [
      "changes",
      "python-services",
      "node-services",
      "security-scan"
    ]
  }

  required_pull_request_reviews {
    dismiss_stale_reviews      = true
    require_code_owner_reviews = true
    required_approving_review_count = 2
  }

  required_linear_history = true
  allow_force_pushes      = false
  allow_deletions         = false
}
```

---

## CODEOWNERS File

Create `.github/CODEOWNERS` to specify required reviewers:

```
# Default owners for everything
* @abos-team/core

# Python services
/services/ @abos-team/python
/packages/shared-python-models/ @abos-team/python

# Node.js/Next.js apps
/apps/command-center/ @abos-team/frontend

# Infrastructure
/.github/ @abos-team/devops
/docker-compose.yml @abos-team/devops
/infrastructure/ @abos-team/devops
```

---

## Bypass Pull Request (Emergency Only)

For emergency hotfixes, use the following process:

1. Create a branch from `main` named `hotfix/description`
2. Make necessary changes
3. Get at least 1 approval
4. Merge to `main` and `develop`
5. Create post-merge documentation in the PR description

---

## Related Files

- [CONTRIBUTING.md](./CONTRIBUTING.md) - Development workflow
- [ci.yml](./workflows/ci.yml) - CI/CD pipeline configuration