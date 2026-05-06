# Ralph + Claude Code: Cephly Production Deployment

This directory contains the Ralph PRD (Product Requirements Document) for deploying cephly_multiagnets to production.

## What is Ralph?

Ralph is an autonomous AI agent loop that runs Claude Code repeatedly until all PRD items are complete. Each iteration is a fresh instance with clean context. Memory persists via git history, `progress.txt`, and `prd.json`.

Learn more: https://github.com/snarktank/ralph

## Files in This Directory

- `prd.json` - The structured PRD with 47 items to complete
- `tasks/prd-cephly-production-deployment.md` - Human-readable PRD document
- `progress.txt` - Current progress tracking (updated after each item)
- `CLAUDE.md` - This file - instructions for Claude Code

## How to Use Ralph with This PRD

### Option 1: Manual Iterations

Run Claude Code with this prompt:

```bash
claude
```

Then in Claude:
```
I am using Ralph to deploy cephly_multiagnets to production.
Please read prd.json and progress.txt, then work on the next pending item.
After completing the item:
1. Update progress.txt to mark it complete
2. Update prd.json to mark status as "completed"
3. Git commit with a descriptive message
4. Tell me what was completed and what's next
```

### Option 2: Continuous Loop (Recommended)

Use the Ralph shell script to automate iterations:

```bash
# Run Ralph continuously until all items are complete
./scripts/ralph/ralph.sh
```

Or with Claude Code specifically:

```bash
# Install ralph skills for Claude
/plugin install ralph-skills@ralph-marketplace

# Then run
/ralph
```

## Workflow

### For Each Iteration:

1. **Read State** - Claude reads `prd.json` and `progress.txt`
2. **Select Next Item** - Pick the next pending item by priority
3. **Implement** - Complete the item's acceptance criteria
4. **Update Progress** - Mark item complete in both files
5. **Commit** - Git commit with descriptive message
6. **Report** - Summarize what was done

### Priority Order:

**CRITICAL** items first (block production):
- Sentry integration
- Prometheus/Grafana
- CI/CD workflows
- K8s deployments
- Security hardening

**HIGH** items next:
- Feature merging
- Runbooks
- Performance optimization

**MEDIUM** items last:
- Helm charts
- Tracing
- Additional docs

## Acceptance Criteria Checklist

Before marking an item complete, verify:

- [ ] All files created/modified per the item specification
- [ ] Code compiles/runs without errors
- [ ] Tests pass (if applicable)
- [ ] Documentation updated (if applicable)
- [ ] Git committed with message: "[Item ID] - [Brief description]"
- [ ] progress.txt updated
- [ ] prd.json status updated to "completed"

## Example Git Commit Messages

```
[1.1] Add Sentry SDK integration for error tracking
[2.1] Create GitHub Actions CI workflow for PR checks
[3.1] Add Kubernetes backend deployment manifests
[4.1] Port eBay and Amazon channel integrations
```

## Commands to Use

### Read Current State
```python
# In Claude, start by reading:
Read("prd.json")
Read("progress.txt")
```

### After Completing an Item
```python
# Update progress.txt
Edit("progress.txt", "- [ ] 1.1 Sentry...", "- [x] 1.1 Sentry...")

# Update prd.json
Edit("prd.json", '"status": "pending"', '"status": "completed"')

# Git commit
Bash("git add -A && git commit -m '[1.1] Add Sentry integration'")
```

## Troubleshooting

### If Claude Gets Stuck
- Check the specific acceptance criteria
- Break the item into smaller sub-tasks
- Commit partial progress

### If Item is Too Large
- Update the PRD to split it
- Focus on MVP version first
- Document what was deferred

### If Tests Fail
- Fix the issue before marking complete
- Update tests if requirements changed
- Document known issues

## Important Notes

1. **Commit Frequently** - Ralph works best with git history
2. **Update Progress** - Always update both files after each item
3. **Be Honest** - If an item is partially done, mark it "in_progress"
4. **Ask for Help** - If stuck on a critical item, stop and ask
5. **Security First** - Never commit secrets, use env vars

## Estimated Timeline

- 47 items total
- ~3.5 hours per item on average
- Total: ~160 hours (4 weeks with 1 engineer)
- With Ralph: Parallelize across multiple sessions

## Success Criteria

All items marked complete when:
- Monitoring dashboards active
- CI/CD pipeline passing
- Kubernetes deployment working
- Security audit passed
- Load testing passed
- Documentation complete
- Production deployment live

## Support

- Ralph docs: https://github.com/snarktank/ralph
- Claude Code docs: https://docs.anthropic.com/en/docs/claude-code
- Cephly blueprint: `marketing/SYSTEM_BLUEPRINT.md`

---

Ready to deploy Cephly to production? Start Ralph and let's go!
