# Disaster Recovery Runbook

## Overview

This document outlines the procedures for recovering the Sales Agent system from various failure scenarios.

## 1. API Service Down

### Symptoms
- Health check endpoint returns error
- Users cannot access the dashboard
- Calls cannot be initiated

### Recovery Steps

1. **Check service status**
   ```bash
   docker-compose ps
   # or on Railway/Fly
   railway status
   fly status
   ```

2. **Check logs**
   ```bash
   docker-compose logs -f api
   # or
   railway logs
   ```

3. **Restart the service**
   ```bash
   docker-compose restart api
   # or
   railway up --detach
   ```

4. **Verify recovery**
   ```bash
   curl https://your-api.com/health
   ```

## 2. Database Connection Issues

### Symptoms
- API returns 500 errors
- Database connection pool exhausted
- Query timeouts

### Recovery Steps

1. **Check database status**
   ```bash
   # For PostgreSQL
   pg_isready -h <host> -p <port>

   # Check connection pool
   psql -c "SELECT count(*) FROM pg_stat_activity;"
   ```

2. **Kill stuck connections**
   ```bash
   psql -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle in transaction';"
   ```

3. **Restart API to reset connections**
   ```bash
   docker-compose restart api
   ```

4. **Scale up database resources** (if on managed service)
   - Railway: Upgrade plan in dashboard
   - AWS RDS: Modify instance type

## 3. Redis Cache Failure

### Symptoms
- API slow response times
- Session issues
- Rate limiting not working

### Recovery Steps

1. **Check Redis status**
   ```bash
   redis-cli ping
   ```

2. **Check memory usage**
   ```bash
   redis-cli info memory
   ```

3. **Clear cache if corrupted**
   ```bash
   redis-cli FLUSHDB
   ```

4. **Restart Redis**
   ```bash
   docker-compose restart redis
   ```

## 4. LiveKit Agent Worker Down

### Symptoms
- Calls not being processed
- Queue building up
- Agent worker metrics missing

### Recovery Steps

1. **Check agent status**
   ```bash
   docker-compose ps agent
   ```

2. **Check agent logs**
   ```bash
   docker-compose logs -f agent
   ```

3. **Restart agent**
   ```bash
   docker-compose restart agent
   ```

4. **Verify agent connection to LiveKit**
   - Check LiveKit dashboard
   - Verify API keys are correct

## 5. Complete System Failure

### Recovery from Backup

1. **Restore database from backup**
   ```bash
   # Railway provides automated backups
   railway backup restore

   # Or restore from manual backup
   pg_restore -d $DATABASE_URL backup.dump
   ```

2. **Verify data integrity**
   ```bash
   # Check row counts
   psql -c "SELECT COUNT(*) FROM leads;"
   psql -c "SELECT COUNT(*) FROM organizations;"
   ```

3. **Restart all services**
   ```bash
   docker-compose down
   docker-compose up -d
   ```

4. **Verify system health**
   ```bash
   ./scripts/health-check.sh
   ```

## 6. Data Corruption

### Recovery Steps

1. **Identify corrupted data**
   ```bash
   # Check for data anomalies
   psql -c "SELECT * FROM leads WHERE created_at > NOW();"
   ```

2. **Stop writes to affected tables**
   - Put API in maintenance mode
   - Notify users of maintenance

3. **Restore from point-in-time backup**
   ```bash
   # Railway supports PITR
   railway backup restore --timestamp "2024-01-15T10:00:00Z"
   ```

4. **Verify data after restore**
   ```bash
   psql -c "SELECT COUNT(*) FROM leads;"
   ```

5. **Resume normal operations**
   - Remove maintenance mode

## 7. Security Incident

### Response Steps

1. **Isolate affected systems**
   ```bash
   # Stop compromised services
   docker-compose stop api
   ```

2. **Change all secrets**
   - JWT_SECRET
   - Database credentials
   - API keys (Twilio, LiveKit, OpenAI)
   - Redis password

3. **Rotate tokens**
   - Force all users to re-login
   - Invalidate all active sessions

4. **Review logs for intrusion**
   ```bash
   # Check for suspicious activity
   grep "401\|403" /var/log/backend/*.log
   ```

5. **Apply security patches**
   ```bash
   pip install --upgrade -r requirements.txt
   ```

6. **Restart services with new secrets**
   ```bash
   docker-compose up -d
   ```

## Contact Information

- **On-call Engineer**: oncall@example.com
- **Database Admin**: dba@example.com
- **Security Team**: security@example.com
- **LiveKit Support**: support@livekit.io

## Monitoring and Alerting

All critical services should trigger alerts when:
- Error rate > 5%
- P95 latency > 500ms
- Service down for > 1 minute
- Database connections > 90% capacity
- Call failure rate > 20%

## Rollback Procedures

### Code Rollback
```bash
# Revert to previous deployment
git revert HEAD
railway up
```

### Database Rollback (Alembic)
```bash
# List revisions
alembic history

# Downgrade
alembic downgrade -1
```

### Full System Rollback
```bash
# Use previous docker image tag
docker-compose down
docker-compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```
