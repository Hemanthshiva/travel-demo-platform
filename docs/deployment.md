# Deployment

## Status and Principles

The project is a learning demo; no hosting platform has been selected and the
application is not production-ready. Azure Container Apps and AWS ECS
Fargate are candidate managed-container options. Docker Compose is for local
development and testing, not production orchestration.

A deployment should use managed PostgreSQL and Redis, a container registry,
secret management, HTTPS, health checks, centralized logging, monitoring,
and controlled database migrations. No real travel or payment integrations
are in scope.

## Production Container Standards

- Use multi-stage builds, pinned dependencies, and minimal base images.
- Run containers as non-root users where possible.
- Exclude development dependencies and secrets from image layers.
- Include health checks and write logs to standard output/error.
- Keep development and production configuration separate.

## Configuration and Secrets

Inject configuration through the platform. Example variable names:

```env
ENVIRONMENT=production
LOG_LEVEL=INFO
DATABASE_URL=<managed-database-secret>
REDIS_URL=<managed-redis-secret>
JWT_SECRET_KEY=<secret-manager-reference>
JWT_ISSUER=travel-platform
JWT_AUDIENCE=travel-platform-api
CORS_ALLOWED_ORIGINS=https://travel.example.com
GROQ_FALLBACK_ENABLED=false
GROQ_API_KEY=<optional-secret-manager-reference>
GROQ_MODEL=llama-3.1-8b-instant
GROQ_MIN_RESULTS_BEFORE_FALLBACK=4
GROQ_CACHE_TTL_HOURS=24
```

Store database credentials, Redis credentials, JWT signing secrets, internal
service credentials, and any enabled Groq API key in Azure Key Vault or AWS
Secrets Manager. Keep `GROQ_FALLBACK_ENABLED=false` unless the external fallback
is intentionally approved. When enabled, holiday destination/date/duration,
traveller count, and safe filter criteria are sent to Groq, incurring provider
network, privacy, rate, and cost considerations. AI GBP prices are estimates,
not offers. Never commit secret values or expose them in
Dockerfiles, image labels, logs, errors, or frontend bundles.

## Azure Option

Candidate services: Azure Container Apps, Azure Container Registry, Azure
Database for PostgreSQL, Azure Cache for Redis, Key Vault, and Application
Insights. A typical deployment sequence is:

1. Build service images and push them to Azure Container Registry.
2. Provision PostgreSQL and Redis.
3. Store secrets in Key Vault.
4. Create a Container Apps environment and deploy the gateway and services.
5. Deploy the Angular frontend.
6. Run service migrations and seed fictional data if required.
7. Configure domains and HTTPS, then validate health endpoints.

For larger workloads, evaluate AKS and its operational overhead.

## AWS Option

Candidate services: ECS Fargate, ECR, RDS for PostgreSQL, ElastiCache for
Redis, Secrets Manager, and CloudWatch. A typical deployment sequence is:

1. Build service images and push them to ECR.
2. Provision RDS PostgreSQL and ElastiCache Redis.
3. Store secrets in Secrets Manager.
4. Configure ECS cluster and task definitions.
5. Deploy backend services and API Gateway, then deploy the frontend.
6. Run migrations as a one-off task.
7. Configure HTTPS through an appropriate load balancer and validate health
   endpoints.

For larger workloads, evaluate EKS and its operational overhead.

## Migrations and Release

Run migrations as a controlled deployment job:

1. Build and publish the service image.
2. Run the migration against the target database.
3. Verify migration success.
4. Deploy or restart application services.
5. Run smoke tests.

Do not automatically run migrations on every production application startup
unless operational risks have been evaluated. Prefer backward-compatible
migrations and define a recovery or forward-fix strategy.

## Scaling and Monitoring

Gateway and stateless services may scale horizontally. Use PostgreSQL or Redis
for shared state, connection pooling, health probes, and idempotency for
safe retries. Avoid in-memory-only authentication state and monitor database
connection limits.

Monitor container restarts, HTTP errors and latency, database/Redis
connectivity, booking and payment failures, authentication failures, resource
usage, and retry activity. Never log passwords, tokens, payment tokens, or
unnecessary personal data.

## Rollback and Production Limitations

Use versioned images and retain a previous deployment revision. Rollback
planning must include traffic controls, migration compatibility, an explicit
database rollback policy, and smoke tests.

This demo is not suitable for real travel or financial transactions.
Production use would require formal threat modeling, security and penetration
testing, real identity-provider integration, payment compliance, audit
logging, disaster recovery, retention and privacy policies, high availability,
and real travel-provider contracts and integrations.
