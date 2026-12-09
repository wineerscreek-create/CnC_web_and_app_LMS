# AWS staging templates

Status: **plan only**. Nothing here creates anything in AWS by itself. These are
the files the step-by-step staging guide (Phase 3) asks you to paste into the AWS
Console. Nothing in this folder is deployed by Render or by the normal CI.

Before using any file, replace the placeholders:

| Placeholder | What to put there | Secret? |
|---|---|---|
| `<ACCOUNT_ID>` | Your 12-digit AWS account id (top-right menu in the Console) | No |
| `<SUFFIX>` | The 6 random characters AWS adds to each Secrets Manager ARN | No |
| `<STAGING_BUCKET_NAME>` | The S3 bucket created in guide step 3.3 | No |
| `<IMAGE_TAG>` | The git commit SHA the ECR push workflow printed | No |
| `<FRONTEND_ORIGIN>` | The frontend URL allowed to call the API, e.g. `https://staging.example.com` | No |

No file here contains a password or key. Secret values live only in AWS Secrets
Manager and are referenced by ARN.

## Files

`ecs/` holds Fargate task definitions (ECS > Task definitions > Create new revision with JSON):

- `api.task-definition.json`: FastAPI on port 8000, behind the load balancer. Run **exactly one** task for now, because live-exam WebSocket state is kept in memory.
- `worker.task-definition.json`: the same image, started with `python -m app.workers.worker`.
- `migrate.task-definition.json`: the same image, started with `python -m app.db.postgres`. Run it as a one-off task before each deploy. The API and worker start with `RUN_MIGRATIONS_ON_STARTUP=false`.
  After the very first migration run, run the same task once more with the command override `python,-m,app.db.sync_app_role`. That sets the `cnc_lms_app` password from `DATABASE_URL`, so the password is never typed anywhere. To rotate it later, change `DATABASE_URL` in the secret, run this again, then restart the services.
- `email.task-definition.json`: the Node email service on port 3001, reachable only from the API through ECS Service Connect (`http://email:3001`). `EMAIL_DRY_RUN=true` in staging.

`iam/` holds IAM policies (IAM > Policies > Create policy > JSON):

- `ecs-execution-secrets-policy.json`: attach to the ECS **execution role**, together with the AWS-managed `AmazonECSTaskExecutionRolePolicy`. It lets ECS read the two staging secrets and create log groups.
- `ecs-task-s3-policy.json`: attach to the ECS **task role**. The app may use only the staging bucket, with no access keys.
- `github-actions-trust-policy.json` and `github-actions-ecr-push-policy.json`: the role that `.github/workflows/aws-ecr-push.yml` assumes through GitHub OIDC. It can only push to the two ECR repositories, and only from `main`.

## Settings the task definitions use

All of them come from `apps/api/app/core/config.py` and `apps/email-service/src`.

- Plain values: `ENV=production`, `RUN_MIGRATIONS_ON_STARTUP=false`, `STORAGE_DRIVER=s3`, `S3_BUCKET`, `S3_REGION`, `TRUSTED_PROXY_HOPS=1` (one load balancer in front), `EMAIL_PROVIDER=nodemailer`, `EMAIL_SERVICE_URL=http://email:3001`, `AI_PROVIDER=mock` for staging, `CORS_ORIGINS`, `PUBLIC_WEB_URL`.
- From Secrets Manager `skillsharp/staging/api`: `DATABASE_URL` (role `cnc_lms_app`), `MIGRATION_DATABASE_URL` (role `cnc_owner`, migrate task only), `REDIS_URL` (`rediss://...`), `JWT_SECRET`, `EMAIL_SERVICE_API_KEY`.
- From Secrets Manager `skillsharp/staging/email`: `MAILJET_API_KEY`, `MAILJET_SECRET_KEY`, `EMAIL_SERVICE_API_KEY`, `EMAIL_FROM`.
