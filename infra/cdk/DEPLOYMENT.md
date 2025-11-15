# Quick Deployment Guide

This guide shows how to deploy the EnergyPlus platform using the uv workspace with VPC Endpoints architecture.

## Prerequisites

- ✅ AWS CLI configured with credentials
- ✅ AWS CDK CLI installed (`npm install -g aws-cdk`)
- ✅ uv package manager installed
- ✅ Docker for building images

## Deployment Options

### Option 1: Development (~$172/month)

**Best for:** Development, testing, staging environments

```bash
# From project root
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export AWS_REGION=us-east-1

# Create alias for convenience
alias cdk='uv run --package infra-cdk --directory infra/cdk cdk'

# Bootstrap CDK (one-time)
cdk bootstrap aws://$AWS_ACCOUNT_ID/$AWS_REGION

# Deploy infrastructure
cdk deploy --all
```

**What you get:**
- 🔒 Complete network isolation via VPC Endpoints
- 💰 Cost-optimized with Fargate Spot and t4g.micro instances
- 📦 Single-AZ VPC Endpoints
- ⚡ 100% Fargate Spot for all services
- 💾 20GB RDS storage (auto-scales to 100GB)

---

### Option 2: Production (~$404/month)

**Best for:** Production workloads with high availability

```bash
# From project root
alias cdk='uv run --package infra-cdk --directory infra/cdk cdk'

# Deploy production configuration
cdk deploy --all --context environment=prod
```

**What you get:**
- 🏗️ Multi-AZ for high availability
- 🔒 Multi-AZ VPC Endpoints
- ⚡ 70% Spot + 30% Fargate for workers (API on regular Fargate)
- 📦 Medium instances for RDS & Redis with replication
- 💾 100GB RDS storage (auto-scales to 500GB)
- 🔐 Deletion protection enabled
- 💿 7-day backups

---

## Complete Deployment Workflow

### Understanding Deployment Modes

The CDK stack supports **two deployment modes** for container images:

#### **Mode 1: Local Development (DockerImageAsset)**
- **Best for:** Local development, testing, first-time deployments
- **How it works:** CDK automatically builds and pushes images during `cdk deploy`
- **Pros:** No manual image building, works immediately on first deploy, no chicken-and-egg problem
- **Cons:** Slower deployments (builds every time), requires Docker on deployment machine
- **When to use:** Local development, initial setup, quick testing

#### **Mode 2: CI/CD with Pre-built Images**
- **Best for:** Production deployments, GitHub Actions, automated pipelines
- **How it works:** CI/CD builds and pushes images to ECR first, then CDK references existing images
- **Pros:** Faster deployments, separation of concerns, optimized caching
- **Cons:** Requires images to be built and pushed before deployment
- **When to use:** Production, automated deployments via GitHub Actions

The mode is controlled by the CDK context parameter `use_prebuilt_images`:
- `false` (default): Mode 1 - CDK builds images
- `true`: Mode 2 - CDK uses pre-built images from ECR

---

### 1. Bootstrap CDK

```bash
# From project root
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export AWS_REGION=us-east-1

uv run --package infra-cdk --directory infra/cdk \
  cdk bootstrap aws://$AWS_ACCOUNT_ID/$AWS_REGION
```

### 2. Deploy Infrastructure (Choose Your Mode)

```bash
# Create alias for convenience
alias cdk='uv run --package infra-cdk --directory infra/cdk cdk'
```

#### **Option A: Local Development Mode (Recommended for First Deploy)**

CDK builds and pushes images automatically - no manual steps needed!

```bash
# Development
cdk deploy --all

# OR Production
cdk deploy --all --context environment=prod
```

This mode:
- ✅ Creates ECR repositories
- ✅ Builds Docker images from `infra/docker/Dockerfile.*`
- ✅ Pushes images to ECR
- ✅ Deploys all infrastructure (Redis uses AWS Public ECR automatically)
- ⏱️ Takes 10-15 minutes (includes build time)

#### **Option B: CI/CD Mode with Pre-built Images**

For production deployments via GitHub Actions or when you've already built images:

```bash
# 1. Build and push images manually (if not using GitHub Actions)
aws ecr get-login-password --region $AWS_REGION | \
  docker login --username AWS --password-stdin \
  $AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com

for SERVICE in api worker ui; do
  REPO_URI="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/energyplus/$SERVICE"
  docker build -f infra/docker/Dockerfile.$SERVICE -t $REPO_URI:dev .
  docker push $REPO_URI:dev
done

# 2. Deploy infrastructure with pre-built images
cdk deploy --all --context use_prebuilt_images=true

# OR for production
cdk deploy --all \
  --context environment=prod \
  --context use_prebuilt_images=true
```

**Note:** GitHub Actions automatically uses pre-built image mode. Redis is pulled from AWS Public ECR automatically. See `.github/workflows/deploy.yml`.

---

### 3. Run Database Migrations

```bash
# Get private subnet IDs
SUBNET_ID=$(aws ec2 describe-subnets \
  --filters "Name=tag:Name,Values=*Private*" \
  --query 'Subnets[0].SubnetId' \
  --output text)

# Get ECS security group
SG_ID=$(aws ecs describe-services \
  --cluster quest-dev \
  --services quest-dev-api \
  --query 'services[0].networkConfiguration.awsvpcConfiguration.securityGroups[0]' \
  --output text)

# Run migrations
aws ecs run-task \
  --cluster quest-dev \
  --task-definition quest-dev-api \
  --launch-type FARGATE \
  --network-configuration '{
    "awsvpcConfiguration": {
      "subnets": ["'$SUBNET_ID'"],
      "securityGroups": ["'$SG_ID'"],
      "assignPublicIp": "DISABLED"
    }
  }' \
  --overrides '{
    "containerOverrides": [{
      "name": "api",
      "command": ["sh", "-c", "cd ../../migrations && alembic upgrade head"]
    }]
  }'
```

### 4. Seed Weather Data (Optional)

```bash
aws ecs run-task \
  --cluster quest-dev \
  --task-definition quest-dev-api \
  --launch-type FARGATE \
  --network-configuration '{
    "awsvpcConfiguration": {
      "subnets": ["'$SUBNET_ID'"],
      "securityGroups": ["'$SG_ID'"],
      "assignPublicIp": "DISABLED"
    }
  }' \
  --overrides '{
    "containerOverrides": [{
      "name": "api",
      "command": ["python", "-m", "scripts.seed_weather"]
    }]
  }'
```

### 5. Access Your Application

```bash
# Get ALB DNS name
ALB_DNS=$(aws cloudformation describe-stacks \
  --stack-name quest-dev-compute \
  --query 'Stacks[0].Outputs[?OutputKey==`LoadBalancerDNS`].OutputValue' \
  --output text)

echo "UI: http://$ALB_DNS/"
echo "API Docs: http://$ALB_DNS/api/docs"
echo "Health: http://$ALB_DNS/healthz"
```

---

## Useful Commands

```bash
# Create alias (add to ~/.bashrc or ~/.zshrc)
alias cdk='uv run --package infra-cdk --directory infra/cdk cdk'

# List all stacks
cdk list

# Show differences before deploying
cdk diff quest-dev-compute

# Synthesize CloudFormation templates (dry-run)
cdk synth quest-dev-network

# Deploy single stack
cdk deploy quest-dev-compute

# Deploy with email notifications
cdk deploy --all --context alarm_email=ops@yourcompany.com

# Deploy with AMD64 platform (instead of default ARM64)
# Useful for developers on Intel/AMD machines or CI/CD environments
cdk deploy --all --context platform=amd64

# Combine multiple context parameters
cdk deploy --all \
  --context environment=prod \
  --context platform=amd64 \
  --context alarm_email=ops@yourcompany.com

# View stack outputs
cdk deploy --outputs-file outputs.json
cat outputs.json | jq
```

**Platform Architecture Options:**
- `arm64` (default): Uses AWS Graviton instances for lower cost (~20% savings)
- `amd64`: Uses x86_64 instances, useful for AMD64-specific dependencies or local development on Intel/AMD machines

---

## Updating the Infrastructure

### Update a Single Stack

```bash
# Make changes to stack file (e.g., infra/cdk/cdk/compute_stack.py)

# Preview changes
cdk diff quest-dev-compute

# Deploy
cdk deploy quest-dev-compute
```

### Update Container Images

#### **Option A: Using Local Dev Mode (Automatic)**

Simply redeploy with CDK - images are rebuilt automatically:

```bash
# CDK rebuilds and pushes images automatically
cdk deploy quest-dev-compute
```

#### **Option B: Using CI/CD Mode (Manual)**

Build, push, and force service update:

```bash
# 1. Build and push new image
SERVICE=api  # or worker, ui
REPO_URI="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/energyplus/$SERVICE"

docker build -f infra/docker/Dockerfile.$SERVICE -t $REPO_URI:dev .
docker push $REPO_URI:dev

# 2. Force ECS service to redeploy
aws ecs update-service \
  --cluster quest-dev \
  --service quest-dev-$SERVICE \
  --force-new-deployment
```

#### **Option C: Using GitHub Actions (Recommended)**

Use the automated workflow:

1. Go to **Actions** tab in GitHub
2. Select **Deploy** workflow
3. Click **Run workflow**
4. Choose:
   - Environment: `dev` or `prod`
   - Target: `docker` (just rebuild images) or `both` (rebuild + redeploy)

This automatically builds, pushes to ECR, and optionally redeploys infrastructure.

---

## Cleanup

### Delete All Resources

```bash
# WARNING: This deletes everything!
cdk destroy --all

# Confirm each stack deletion
# Type 'y' when prompted
```

### Delete Specific Stacks

```bash
# Delete in reverse dependency order
cdk destroy quest-dev-monitoring
cdk destroy quest-dev-compute
cdk destroy quest-dev-storage
cdk destroy quest-dev-cache
cdk destroy quest-dev-database
cdk destroy quest-dev-network
```

---

## Troubleshooting

### "CDK command not found"

Make sure to use the full uv command or create the alias:
```bash
alias cdk='uv run --package infra-cdk --directory infra/cdk cdk'
```

### "Stack dependencies" error

Always deploy in order:
1. network
2. database, cache, storage (parallel)
3. compute
4. monitoring

Or use `cdk deploy --all` to handle automatically.

### ECS Tasks Not Starting

**Problem:** Tasks fail to start or pull container images

```bash
# Check VPC Endpoints status
aws ec2 describe-vpc-endpoints \
  --filters "Name=vpc-id,Values=<VPC_ID>" \
  --query 'VpcEndpoints[*].[ServiceName,State]' \
  --output table

# Check task failures
aws ecs describe-tasks \
  --cluster quest-dev \
  --tasks $(aws ecs list-tasks --cluster quest-dev --query 'taskArns[0]' --output text)
```

**Common issues:**
- ECR VPC Endpoints not available → Check network stack deployed correctly
- Security groups blocking HTTPS → Check VPC Endpoint security group allows port 443
- Secrets Manager access issues → Verify Secrets Manager VPC Endpoint exists

### "Resource being used by another resource"

Some resources (like VPC) can't be deleted if they have dependencies. Delete stacks in reverse order.

### VPC Endpoint DNS Issues

**Problem:** Cannot resolve AWS service endpoints

```bash
# Test DNS resolution from ECS task
aws ecs execute-command \
  --cluster quest-dev \
  --task <TASK_ID> \
  --container api \
  --interactive \
  --command "nslookup ecr.api.us-east-1.amazonaws.com"
```

**Solution:** Ensure VPC Endpoints have private DNS enabled (should be enabled by default)

### Redis Container Cannot Pull Image (I/O Timeout)

**Problem:** Redis task fails with `CannotPullContainerError: dial tcp ... i/o timeout` when pulling from Docker Hub

**Cause:** Redis task runs in `PRIVATE_ISOLATED` subnet with no internet access. VPC endpoints only provide access to AWS services (ECR, ECS, etc.), not Docker Hub.

**Solution:** The stack now builds a Redis Docker image asset locally and stores it in your private ECR account during `cdk deploy`. ECS tasks pull the cached image through the existing ECR + S3 VPC endpoints, so no outbound internet is required. Make sure you redeployed the `ComputeStack` after pulling the latest infra code.

### EFS Mount Access Denied

**Problem:** Worker or API tasks fail with `ResourceInitializationError ... mount.nfs4: access denied by server while mounting 127.0.0.1:/`.

**Cause:** ECS was attempting to mount EFS without using the dedicated access point, so POSIX permissions on `/artifacts` rejected the connection.

**Solution:** The compute stack now mounts EFS via the artifacts access point with IAM authorization. Redeploy the compute stack (`cdk deploy "*ComputeStack"`) so the task definition picks up the new configuration.

### Database Connection Timeout

**Problem:** API/worker logs show `psycopg2.OperationalError ... connection to server at ... port 5432 failed: Connection timed out`.

**Cause:** The RDS instance previously used the default security group, which blocked ingress from the private subnets where ECS tasks run.

**Solution:** RDS now uses a dedicated security group that allows PostgreSQL traffic from the VPC CIDR. Redeploy the database stack (`cdk deploy "*DatabaseStack"`) followed by the compute stack so new tasks reuse the updated database endpoint/Security Group association.

### ECR Image Not Found on First Deploy

**Problem:** `cdk deploy` fails with "image not found" error

**Cause:** You're using CI/CD mode (`use_prebuilt_images=true`) but images don't exist in ECR yet

**Solution 1:** Use local dev mode (default) for first deploy
```bash
# Don't specify use_prebuilt_images - let CDK build images
cdk deploy --all
```

**Solution 2:** Build and push images first, then deploy
```bash
# 1. Deploy StorageStack to create ECR repos
cdk deploy "*StorageStack"

# 2. Build and push images manually (Redis image handled automatically via CDK asset)
for SERVICE in api worker ui; do
  REPO_URI="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/energyplus/$SERVICE"
  docker build -f infra/docker/Dockerfile.$SERVICE -t $REPO_URI:dev .
  docker push $REPO_URI:dev
done

# 3. Deploy remaining stacks with pre-built images
cdk deploy --all --context use_prebuilt_images=true
```

**Solution 3:** Use GitHub Actions workflow (handles everything automatically)

### CDK Build Takes Too Long

**Problem:** `cdk deploy` takes 10+ minutes due to image building

**Cause:** Using local dev mode (DockerImageAsset) which builds on every deploy

**Solution:** Switch to CI/CD mode with pre-built images
```bash
# Build once manually
# ... (see above)

# Then use pre-built images for faster deploys
cdk deploy --all --context use_prebuilt_images=true
```

Or use GitHub Actions for optimized builds with caching.

---

## Monitoring Costs

```bash
# View current month costs
aws ce get-cost-and-usage \
  --time-period Start=$(date +%Y-%m-01),End=$(date +%Y-%m-%d) \
  --granularity MONTHLY \
  --metrics BlendedCost \
  --group-by Type=SERVICE

# Set up cost alerts
aws budgets create-budget \
  --account-id $AWS_ACCOUNT_ID \
  --budget file://budget.json \
  --notifications-with-subscribers file://notifications.json
```

---

## Next Steps

- ✅ Set up CI/CD with GitHub Actions
- ✅ Add custom domain with Route53 + ACM
- ✅ Enable AWS Backup for production
- ✅ Configure AWS WAF rules
- ✅ Set up Cost Explorer reports
- ✅ Review security group rules
- ✅ Enable CloudWatch Container Insights

See [COST_OPTIMIZATION.md](./COST_OPTIMIZATION.md) for detailed cost-saving strategies.

---

## Architecture Notes

### VPC Endpoints

This deployment uses **VPC Endpoints (AWS PrivateLink)** instead of NAT Gateway/Instance:

**Benefits:**
- 🔒 Complete network isolation
- 🛡️ No internet access from private subnets
- 📊 Better compliance (HIPAA, PCI-DSS, FedRAMP)
- ⚡ Lower latency via AWS backbone

**Endpoints deployed:**
- ECR API, ECR Docker (container images)
- ECS, ECS Agent, ECS Telemetry (orchestration)
- CloudWatch Logs (logging)
- Secrets Manager (credentials)
- S3 Gateway (FREE, for ECR layers)

**Cost:** ~$52/month for dev (1 AZ), ~$104/month for prod (2 AZ)

See [README.md](./README.md) for architecture details.
