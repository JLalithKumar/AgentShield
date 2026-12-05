# AgentShield — AWS Managed Deployment Runbook (`ap-south-1`)

**Branch:** `feature/aws-managed-deployment`
**Base Commit / Checkpoint:** `34b9255` (`v2.0.0-rc.1`)
**Target Region:** `ap-south-1` (Mumbai)
**Architecture:** CloudFront (HTTPS) → Private S3 + OAC (SPA Frontend with separate hashed asset vs entry-document caching) & Internal ALB (restricted to `CloudFront-VPCOrigins-Service-SG`) via CloudFront VPC Origin → ECS Fargate (`1 vCPU / 2 GB`, non-root `10001:10001`, single Uvicorn worker, AWS RDS CA bundle + PostgreSQL `verify-full` TLS) → Private RDS PostgreSQL 16 (deletion-protected, final snapshot retained, `rds.force_ssl = 1`) & AWS Secrets Manager

---

## 1. Security & Architecture Controls Implemented

1. **Two-Stage Fail-Closed Rollout (`ecs_desired_count = 0` → `1`):**
   - Stage 1 provisions VPC, subnets, ECR, RDS, ALB, CloudFront, S3, IAM, and Secrets Manager with `ecs_desired_count = 0`.
   - Stage 2 activation (`ecs_desired_count = 1`) is gated in [ecs.tf](../infra/terraform/aws-staging/ecs.tf) by `data.aws_ecr_image.backend` and `ephemeral.aws_secretsmanager_secret_version.groq_api_key_active` — requiring a pushed immutable `sha256:<64-hex>` ECR digest AND a valid non-placeholder `GROQ_API_KEY` in Secrets Manager before any task starts (never storing `GROQ_API_KEY` in `terraform.tfstate`).
2. **CloudFront VPC Origin Security-Group Bootstrap:**
   - [network.tf](../infra/terraform/aws-staging/network.tf) creates `aws_security_group.alb` with zero CIDR ingress.
   - [frontend_and_cloudfront.tf](../infra/terraform/aws-staging/frontend_and_cloudfront.tf) resolves AWS-managed `CloudFront-VPCOrigins-Service-SG` after `aws_cloudfront_vpc_origin.backend` initializes and binds `aws_vpc_security_group_ingress_rule.alb_from_cloudfront_vpc_origin` strictly on TCP `80`.
3. **Restricted Forwarded-Header & Client IP Validation:**
   - Removed `--forwarded-allow-ips "*"` in [backend/Dockerfile](../backend/Dockerfile) (`--no-proxy-headers`), removed wildcard `*` defaults in [backend/app/core/config.py](../backend/app/core/config.py) & [backend/app/main.py](../backend/app/main.py), wired `TRUSTED_PROXY_HOSTS` to `join(",", var.private_subnet_cidrs)` in [ecs.tf](../infra/terraform/aws-staging/ecs.tf), and hardened `get_client_ip()` in [backend/app/core/rate_limit.py](../backend/app/core/rate_limit.py) to walk `X-Forwarded-For` right-to-left only for explicit trusted proxy peers.
4. **PostgreSQL `verify-full` TLS & Official AWS RDS CA Bundle:**
   - [backend/Dockerfile](../backend/Dockerfile) installs and verifies `https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem` at `/etc/ssl/certs/rds-global-bundle.pem` (`PGSSLROOTCERT`).
   - [rds_and_secrets.tf](../infra/terraform/aws-staging/rds_and_secrets.tf), [ecs.tf](../infra/terraform/aws-staging/ecs.tf), and [session.py](../backend/app/database/session.py) enforce `sslmode=verify-full` with readable CA bundle verification.
5. **Fail-Closed Startup Initialization:**
   - [main.py](../backend/app/main.py) and [session.py](../backend/app/database/session.py) propagate any schema migration or `ensure_default_agent_seeded()` failure so broken containers exit instead of serving partial state.
6. **Terraform State & Plan Protection:**
   - [.gitignore](../.gitignore) and [.dockerignore](../.dockerignore) exclude `*.tfstate*`, `*.tfplan`, `tfplan`, `*.plan`, `backend.hcl`, `backend.tf`, `*.tfvars`, `*.pem`, `*.key`, and `*.crt`.
   - [backend.tf.example](../infra/terraform/aws-staging/backend.tf.example) & [backend.hcl.example](../infra/terraform/aws-staging/backend.hcl.example) provide encrypted, locked remote S3 state templates; ephemeral secret checks avoid writing `GROQ_API_KEY` into state.
7. **RDS Deletion Protection & Final Snapshot Retention:**
   - [variables.tf](../infra/terraform/aws-staging/variables.tf) and [rds_and_secrets.tf](../infra/terraform/aws-staging/rds_and_secrets.tf) default `rds_deletion_protection = true` and `rds_skip_final_snapshot = false` with unique `random_id`-suffixed final snapshot identifiers.
8. **Direct Operator AWS Budgets Email Notifications (Alerts Only):**
   - [cost_controls.tf](../infra/terraform/aws-staging/cost_controls.tf) delivers `ACTUAL > 80%` and `FORECASTED > 100%` billing alerts directly via `subscriber_email_addresses` (no broken unpermitted SNS publish policy). Budget thresholds are **alerts only, not hard spending caps**.
9. **Separated Frontend Static Asset vs SPA Entry Caching:**
   - [frontend_and_cloudfront.tf](../infra/terraform/aws-staging/frontend_and_cloudfront.tf) routes `/assets/*` (Vite hashed bundles) through `CachingOptimized` without SPA URL rewriting, while `default_cache_behavior` (`/index.html` and SPA routes) uses `CachingDisabled` + the `spa_routing` CloudFront Function so updated asset hashes take effect immediately.
10. **Approver Identity Binding & Consistent `staging` Governance:**
    - [ecs.tf](../infra/terraform/aws-staging/ecs.tf) injects both `AGENTSHIELD_RELEASE_APPROVERS` (`emails`) and `AGENTSHIELD_RELEASE_APPROVER_IDENTITIES` (`identities`) from Secrets Manager JSON (`release-approver-binding`).
    - [seed_service.py](../backend/app/services/seed_service.py), [customer.py](../backend/app/api/customer.py), [evaluations.py](../backend/app/api/evaluations.py), [agents.py](../backend/app/api/agents.py), [deployments.py](../backend/app/api/deployments.py), [deployment_controller.py](../backend/app/services/deployment_controller.py), [AgentStudioWorkspace.jsx](../frontend/src/studio/AgentStudioWorkspace.jsx), and [PoliciesAndAudit.jsx](../frontend/src/shield/PoliciesAndAudit.jsx) consistently bind baseline resolution, evaluations, promotions, rollbacks, and NovaBank serving to `settings.AGENT_DEFAULT_ENVIRONMENT` (`"staging"`).
11. **ECS IAM Policy & Secret Version Ordering + ECR Retention Protection:**
    - `aws_ecs_service.backend` explicitly `depends_on` IAM inline policies, ALB CloudFront ingress rule, and Secrets Manager initial versions.
    - [ecr_and_iam.tf](../infra/terraform/aws-staging/ecr_and_iam.tf) protects all release and rollback tags (`v*`, `release-*`, `rollback-*`, `staging-*`) from automated ECR expiration.

---

## 2. Exact Operator PowerShell Deployment Commands

> [!CAUTION]
> Review `terraform plan` carefully before authorizing any billable `terraform apply`. Treat local `tfstate` and saved `tfplan` files as secrets (they contain generated RDS & receipt-signing credentials); prefer an encrypted S3 backend (`backend.tf` + `backend.hcl`).

### Phase 0 — Build Context Verification & Hardened Backend Image
```powershell
# Verify Docker context excludes secrets, .git, local DBs, frontend, infra, and Terraform plans/state
$env:DOCKER_BUILDKIT = '0'
docker build --pull=false -f backend/Dockerfile -t agentshield-backend:v2.0.0-rc.1 .

# Confirm non-root user and official AWS RDS CA bundle inside image
docker run --rm --entrypoint id agentshield-backend:v2.0.0-rc.1
docker run --rm --entrypoint python agentshield-backend:v2.0.0-rc.1 -c "import ssl; ctx=ssl.create_default_context(cafile='/etc/ssl/certs/rds-global-bundle.pem'); print('CA_COUNT:', len(ctx.get_ca_certs()))"
```

### Phase 1 — State Configuration & Stage 1 Infrastructure Bootstrap (`ecs_desired_count = 0`)
```powershell
cd infra\terraform\aws-staging

# 1. Configure variables (set budget_alert_emails; keep ecs_desired_count = 0 & backend_image_tag_or_digest = "")
Copy-Item terraform.tfvars.example terraform.tfvars

# 2. (Recommended) Configure encrypted, locked remote S3 state before init
# Ensure S3 bucket has Block Public Access + Versioning + SSE-KMS/AES256 enabled
Copy-Item backend.tf.example backend.tf
Copy-Item backend.hcl.example backend.hcl
# Edit backend.hcl with your state bucket name, then:
terraform init -backend-config=backend.hcl
# (Or if using strictly local state temporarily, skip copying backend.tf and run: terraform init)

terraform fmt -check -recursive
terraform validate

# 3. Review Stage 1 bootstrap plan (creates VPC, SGs, IGW, ECR, RDS, ALB, CloudFront + VPC Origin, S3, Secrets, ECS desired_count=0)
terraform plan -out=tfplan
# Lock down local plan file permissions while reviewing
icacls tfplan /inheritance:r /grant:r "$($env:USERNAME):(F)"

# 4. Apply Stage 1 ONLY after explicit approval, then remove saved plan containing generated secrets
terraform apply tfplan
Remove-Item tfplan -Force
```

### Phase 2 — Inject `GROQ_API_KEY` & Publish Immutable ECR Digest
```powershell
# Inject live Groq API key out of band (never via git or .tfvars)
$GROQ_SECRET_ARN = terraform -chdir=infra/terraform/aws-staging output -raw groq_api_key_secret_arn
$GROQ_KEY_SECURE = Read-Host "Enter GROQ_API_KEY" -AsSecureString
$GROQ_KEY_PLAIN = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
  [Runtime.InteropServices.Marshal]::SecureStringToBSTR($GROQ_KEY_SECURE)
)
aws secretsmanager put-secret-value `
  --region ap-south-1 `
  --secret-id $GROQ_SECRET_ARN `
  --secret-string $GROQ_KEY_PLAIN
Remove-Variable GROQ_KEY_PLAIN

# Authenticate Docker to ECR & push tagged release image (preserved from ECR expiry)
$ECR_URL = terraform -chdir=infra/terraform/aws-staging output -raw ecr_repository_url
$ECR_REGISTRY = $ECR_URL.Split('/')[0]
aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin $ECR_REGISTRY

docker tag agentshield-backend:v2.0.0-rc.1 "$ECR_URL:v2.0.0-rc.1"
docker push "$ECR_URL:v2.0.0-rc.1"

# Capture exact immutable @sha256 digest from ECR
$IMAGE_DIGEST = aws ecr describe-images `
  --region ap-south-1 `
  --repository-name ($ECR_URL.Split('/')[1]) `
  --image-ids imageTag=v2.0.0-rc.1 `
  --query 'imageDetails[0].imageDigest' `
  --output text
Write-Host "Immutable Digest: $IMAGE_DIGEST"
```

### Phase 3 — Activate Stage 2 Backend Service (`ecs_desired_count = 1`)
```powershell
cd infra\terraform\aws-staging

# Plan & apply Stage 2 activation with exact @sha256 digest (Terraform checks both ECR digest existence & valid Groq secret)
terraform plan `
  -var="backend_image_tag_or_digest=$IMAGE_DIGEST" `
  -var="ecs_desired_count=1" `
  -out=tfplan
icacls tfplan /inheritance:r /grant:r "$($env:USERNAME):(F)"

terraform apply tfplan
Remove-Item tfplan -Force
```
Update `terraform.tfvars` so `backend_image_tag_or_digest = "sha256:..."` and `ecs_desired_count = 1` match the activated state.

### Phase 4 — Interactive Approver Provisioning & Identity Binding (Zero Bastion)
```powershell
$CLUSTER = terraform -chdir=infra/terraform/aws-staging output -raw ecs_cluster_name
$SERVICE = terraform -chdir=infra/terraform/aws-staging output -raw ecs_service_name
$TASK_ARN = aws ecs list-tasks --region ap-south-1 --cluster $CLUSTER --service-name $SERVICE --desired-status RUNNING --query 'taskArns[0]' --output text

# Run interactive provisioning inside the VPC against private verify-full RDS
aws ecs execute-command `
  --region ap-south-1 `
  --cluster $CLUSTER `
  --task $TASK_ARN `
  --container agentshield-backend `
  --interactive `
  --command "python scripts/provision_release_approver.py --email approver@company.com"

# Store returned email + 64-hex identity fingerprint into Secrets Manager JSON, then roll task cleanly
$APPROVER_SECRET_ARN = terraform -chdir=infra/terraform/aws-staging output -raw release_approver_binding_secret_arn
$BINDING_JSON = '{"emails":"approver@company.com","identities":"<64-hex-sha256-from-script>"}'
aws secretsmanager put-secret-value `
  --region ap-south-1 `
  --secret-id $APPROVER_SECRET_ARN `
  --secret-string $BINDING_JSON

aws ecs update-service --region ap-south-1 --cluster $CLUSTER --service $SERVICE --force-new-deployment
aws ecs wait services-stable --region ap-south-1 --cluster $CLUSTER --services $SERVICE
```

### Phase 5 — Frontend Build & Separated Cache Upload
```powershell
# Build SPA pointing to same-origin CloudFront /api proxy
npm --prefix frontend ci
$env:VITE_API_BASE_URL = "/api"
npm --prefix frontend run build

$S3_BUCKET = terraform -chdir=infra/terraform/aws-staging output -raw frontend_s3_bucket
$CF_DIST_ID = terraform -chdir=infra/terraform/aws-staging output -raw cloudfront_distribution_id
$CF_URL = terraform -chdir=infra/terraform/aws-staging output -raw cloudfront_domain

# 1. Upload hashed /assets/* first with long-lived immutable cache headers
aws s3 sync frontend\dist\assets "s3://$S3_BUCKET/assets" `
  --region ap-south-1 `
  --cache-control "public, max-age=31536000, immutable"

# 2. Sync root SPA documents (index.html, favicon/robots) with no-cache headers
aws s3 sync frontend\dist "s3://$S3_BUCKET" `
  --region ap-south-1 `
  --exclude "assets/*" `
  --cache-control "no-cache, no-store, must-revalidate"

# 3. Clean stale old bundles only after new index.html references are live, then invalidate SPA entry paths
aws s3 sync frontend\dist "s3://$S3_BUCKET" --region ap-south-1 --delete `
  --exclude "*" --include "assets/*" `
  --cache-control "public, max-age=31536000, immutable"
aws cloudfront create-invalidation --distribution-id $CF_DIST_ID --paths "/index.html" "/"

# 4. Verify live staging endpoints & consistent staging governance environment
curl.exe -fsS "$CF_URL/api/health"
curl.exe -fsS "$CF_URL/api/ready"
curl.exe -fsS "$CF_URL/api/customer/active-agent"
```

---

## 3. Rollback Procedures

### A. Container Release Rollback (Rollback ECS to Previous Immutable Digest)
```powershell
# Identify prior immutable digest (release & rollback tags are retained by ECR lifecycle policy)
$ECR_URL = terraform -chdir=infra/terraform/aws-staging output -raw ecr_repository_url
aws ecr describe-images --region ap-south-1 --repository-name ($ECR_URL.Split('/')[1]) --query 'imageDetails[*].[imageTags[0],imageDigest,imagePushedAt]' --output table

# Re-point ECS task definition to the previous verified digest (0/100 deployment prevents overlapping workers)
cd infra\terraform\aws-staging
$PREVIOUS_DIGEST = "sha256:<previous-verified-64-hex>"
terraform plan -var="backend_image_tag_or_digest=$PREVIOUS_DIGEST" -var="ecs_desired_count=1" -out=tfplan
terraform apply tfplan
Remove-Item tfplan -Force
```

### B. Agent Governance Rollback (Rollback NovaBank Active Agent Version)
- Use AgentStudio → **Controlled Deployments** → **Controlled Rollback** (`POST /api/deployments/{deployment_id}/rollback` authenticated as a bound release approver), or via CLI with a bound approver token. Only versions with verified prior `ALLOW` approval (or the seeded canonical `staging` baseline) are eligible.

---

## 4. Clean Teardown (Preserving Final Snapshot by Default)

```powershell
# 1. Disable deletion protection explicitly if tearing down staging intentionally (retains final RDS snapshot)
cd infra\terraform\aws-staging
terraform apply -var="rds_deletion_protection=false" -var="rds_skip_final_snapshot=false" -var="ecs_desired_count=0"

# 2. Empty versioned S3 frontend bucket if destroying bucket
$S3_BUCKET = terraform output -raw frontend_s3_bucket
aws s3 rm "s3://$S3_BUCKET" --recursive --region ap-south-1

# 3. Destroy infrastructure (takes final RDS snapshot automatically; delete ECR images separately if removing repo)
terraform destroy
```
