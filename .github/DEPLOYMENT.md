# Deployment Environments Configuration
# This file documents the deployment environments for aBOS PE Engine

environments:
  # ===========================================================================
  # DEVELOPMENT ENVIRONMENT
  # ===========================================================================
  development:
    name: development
    description: "Development environment for feature integration and testing"
    branch: develop
    auto_deploy: true
    url: "https://dev.abos.internal"

    services:
      command-center:
        url: "https://dev.abos.internal:3000"
        replicas: 1
      cephly-temporal:
        url: "https://dev.abos.internal:8000"
        replicas: 1
      vate-scraper:
        url: "https://dev.abos.internal:8001"
        replicas: 1
      callum-voice-backend:
        url: "https://dev.abos.internal:8002"
        replicas: 1
      voltagent-service:
        url: "https://dev.abos.internal:3001"
        replicas: 1

    infrastructure:
      postgres:
        host: "dev-postgres.abos.internal"
        port: 5432
      temporal:
        host: "dev-temporal.abos.internal"
        port: 7233
      redis:
        host: "dev-redis.abos.internal"
        port: 6379

    secrets:
      required:
        - ANTHROPIC_API_KEY
        - OPENAI_API_KEY
        - DATABASE_URL
        - REDIS_URL
        - OPENCLAW_API_KEY

  # ===========================================================================
  # STAGING ENVIRONMENT
  # ===========================================================================
  staging:
    name: staging
    description: "Staging environment for pre-production validation"
    branch: main
    auto_deploy: true
    url: "https://staging.abos.internal"

    services:
      command-center:
        url: "https://staging.abos.internal:3000"
        replicas: 2
      cephly-temporal:
        url: "https://staging.abos.internal:8000"
        replicas: 2
      vate-scraper:
        url: "https://staging.abos.internal:8001"
        replicas: 1
      callum-voice-backend:
        url: "https://staging.abos.internal:8002"
        replicas: 2
      voltagent-service:
        url: "https://staging.abos.internal:3001"
        replicas: 2

    infrastructure:
      postgres:
        host: "staging-postgres.abos.internal"
        port: 5432
      temporal:
        host: "staging-temporal.abos.internal"
        port: 7233
      redis:
        host: "staging-redis.abos.internal"
        port: 6379

    secrets:
      required:
        - ANTHROPIC_API_KEY
        - OPENAI_API_KEY
        - DATABASE_URL
        - REDIS_URL
        - OPENCLAW_API_KEY
        - DOCUSIGN_API_KEY
        - SMTP_HOST
        - SMTP_USER
        - SMTP_PASSWORD

  # ===========================================================================
  # PRODUCTION ENVIRONMENT
  # ===========================================================================
  production:
    name: production
    description: "Production environment for live traffic"
    branch: main
    auto_deploy: false  # Requires manual approval
    url: "https://abos.pe.internal"

    services:
      command-center:
        url: "https://abos.pe.internal:3000"
        replicas: 3
        health_check_path: "/api/health"
      cephly-temporal:
        url: "https://abos.pe.internal:8000"
        replicas: 3
        health_check_path: "/health"
      vate-scraper:
        url: "https://abos.pe.internal:8001"
        replicas: 2
        health_check_path: "/health"
      callum-voice-backend:
        url: "https://abos.pe.internal:8002"
        replicas: 3
        health_check_path: "/health"
      voltagent-service:
        url: "https://abos.pe.internal:3001"
        replicas: 3
        health_check_path: "/health"

    infrastructure:
      postgres:
        host: "prod-postgres.abos.internal"
        port: 5432
        ssl: true
      temporal:
        host: "prod-temporal.abos.internal"
        port: 7233
        tls: true
      redis:
        host: "prod-redis.abos.internal"
        port: 6379
        ssl: true

    secrets:
      required:
        - ANTHROPIC_API_KEY
        - OPENAI_API_KEY
        - DATABASE_URL
        - REDIS_URL
        - OPENCLAW_API_KEY
        - OPENCLAW_PRIVATE_KEY
        - DOCUSIGN_API_KEY
        - SMTP_HOST
        - SMTP_USER
        - SMTP_PASSWORD
        - BRIGHTDATA_PROXY_URL
        - LIVEKIT_API_KEY
        - LIVEKIT_API_SECRET
        - TWILIO_ACCOUNT_SID
        - TWILIO_AUTH_TOKEN

    # Production requires:
    # 1. Manual approval from 2 reviewers
    # 2. All status checks passing
    # 3. Security scan completed
    # 4. Integration tests passing
    approval:
      required_approvers: 2
      required_teams:
        - abos-core
      required_checks:
        - python-services (callum-voice-backend)
        - python-services (cephly-temporal)
        - python-services (vate-scraper)
        - node-services (command-center)
        - node-services (voltagent-service)
        - security-scan
        - integration-tests