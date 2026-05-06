# LiveKit Sales Agent - Documentation Index

This documentation package provides a comprehensive overview of the LiveKit AI Sales Agent system.

## Quick Navigation

| Document | Description |
|----------|-------------|
| [SYSTEM_OVERVIEW.md](./SYSTEM_OVERVIEW.md) | Executive summary, technology stack, architecture diagram |
| [ARCHITECTURE_DEEP_DIVE.md](./ARCHITECTURE_DEEP_DIVE.md) | Detailed component architecture, API flows, deployment topology |
| [API_REFERENCE.md](./API_REFERENCE.md) | Complete API endpoint documentation |
| [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) | Database entities, relationships, ERD |
| [BUSINESS_LOGIC.md](./BUSINESS_LOGIC.md) | Business processes, workflows, state transitions |
| [INTEGRATION_GUIDE.md](./INTEGRATION_GUIDE.md) | External service integrations |
| [IMPLEMENTATION_STATUS.md](./IMPLEMENTATION_STATUS.md) | Completed features, known issues, technical debt |
| [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md) | Setup instructions, environment config, troubleshooting |

## Additional Resources

- [README.md](../README.md) - Project readme with quick start
- [ARCHITECTURE.md](../ARCHITECTURE.md) - Original architecture document
- [API.md](../API.md) - Original API documentation
- [DEPLOYMENT.md](../DEPLOYMENT.md) - Original deployment guide
- [SECURITY.md](../SECURITY.md) - Security considerations
- [STARTUP_GUIDE.md](../STARTUP_GUIDE.md) - Local development setup

## Architecture Summary

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Dashboard  │────▶│   Backend    │────▶│   Agent     │
│  (Next.js)  │     │  (FastAPI)  │     │ (LiveKit)   │
└─────────────┘     └─────────────┘     └─────────────┘
                           │                    │
                           ▼                    ▼
                    ┌─────────────┐     ┌─────────────┐
                    │ PostgreSQL  │     │   Twilio    │
                    │   + Redis   │     │   + AI      │
                    └─────────────┘     └─────────────┘
```

## Key Metrics

- **Version:** 2.0.0
- **API Endpoints:** 40+
- **Database Tables:** 10+
- **External Integrations:** 7+ (Twilio, LiveKit, Deepgram, ElevenLabs, OpenAI, HubSpot, PostgreSQL, Redis)
