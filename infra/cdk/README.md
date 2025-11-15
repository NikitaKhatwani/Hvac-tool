# EnergyPlus Platform - AWS CDK Infrastructure

Production-ready AWS infrastructure for the EnergyPlus building simulation platform using AWS CDK (Python).

## 🎯 Security-First Architecture

This infrastructure uses **VPC Endpoints (AWS PrivateLink)** for maximum security and compliance. All AWS service traffic stays within the AWS network with **complete network isolation**.

| Tier | Monthly Cost | Use Case |
|------|--------------|----------|
| **Development** | **~$172** | Development, testing, staging |
| **Production** | **~$404** | Production workloads with HA |

**🔒 Zero internet access** from private subnets - all traffic via VPC Endpoints!

---

## 📋 Quick Start

All commands run from **project root** using the uv workspace:

```bash
# Create convenient alias
alias cdk='uv run --package infra-cdk --directory infra/cdk cdk'

# Bootstrap CDK (one-time)
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
cdk bootstrap aws://$AWS_ACCOUNT_ID/us-east-1

# Deploy infrastructure
cdk deploy --all
```

See **[DEPLOYMENT.md](./DEPLOYMENT.md)** for complete deployment guide.

---

## 🏗️ Architecture

### Stack Overview

| Stack | Resources | Purpose |
|-------|-----------|---------|
| **NetworkStack** | VPC, VPC Endpoints, Security Groups | Networking foundation with PrivateLink |
| **DatabaseStack** | RDS PostgreSQL 16, Secrets Manager | Application database |
| **CacheStack** | ElastiCache Redis 7.1 | Celery broker & caching |
| **StorageStack** | EFS, ECR repositories | Shared artifacts & images |
| **ComputeStack** | ECS Fargate + Spot, ALB, Services | Application compute |
| **MonitoringStack** | CloudWatch Dashboards, Alarms, SNS | Observability |

### Architecture Diagram

```
┌─────────────────────────────────────────┐
│ Users                                   │
└────────────┬────────────────────────────┘
             │
      ┌──────▼──────┐
      │ Route 53    │ (Optional)
      │ CloudFront  │
      └──────┬──────┘
             │
┌────────────▼────────────────────────────┐
│ Application Load Balancer (ALB)        │
│ - /api/* → API Service                 │
│ - /* → UI Service                      │
└────────┬───────────────────────────────┘
         │
┌────────▼───────────────────────────────┐
│ ECS Fargate Cluster (Private Isolated) │
│ ┌─────────────┐  ┌─────────────────┐  │
│ │ API Service │  │ Worker Service  │  │
│ │ (Spot/Reg)  │  │ (100% Spot)     │  │
│ └─────────────┘  └─────────────────┘  │
│ ┌─────────────┐                        │
│ │ UI Service  │                        │
│ │ (Regular)   │                        │
│ └─────────────┘                        │
└─┬──────────┬──────────┬────────────────┘
  │          │          │
  ▼          ▼          ▼
┌────┐  ┌────────┐  ┌─────┐
│RDS │  │ Redis  │  │ EFS │
│PG16│  │ 7.1    │  │     │
└─┬──┘  └────┬───┘  └──┬──┘
  │          │         │
  └──────────┼─────────┘
             │
     ┌───────▼────────┐
     │  VPC Endpoints │
     │  (PrivateLink) │
     │  - ECR API     │
     │  - ECR Docker  │
     │  - ECS         │
     │  - Logs        │
     │  - Secrets     │
     │  - S3 Gateway  │
     └────────────────┘
```

### Network Architecture

**Private Isolated Subnets** - No internet gateway, no NAT
- ECS tasks run in private subnets with zero internet access
- All AWS API calls go through VPC Endpoints (PrivateLink)
- Traffic never leaves AWS network backbone

**VPC Endpoints** (8 total):
1. **ECR API** - Docker registry authentication
2. **ECR Docker** - Container image pulls
3. **CloudWatch Logs** - Container logging
4. **ECS** - Task orchestration
5. **ECS Agent** - Fargate agent communication
6. **ECS Telemetry** - Monitoring data
7. **Secrets Manager** - Credential access
8. **S3 Gateway** - ECR image layers (FREE!)

---

## 💰 Cost Breakdown

### Development (~$172/month)

**Deploy:** `cdk deploy --all`

| Service | Configuration | Monthly Cost |
|---------|--------------|--------------|
| **VPC Endpoints** | 7 Interface Endpoints (1 AZ) | $52 |
| **RDS PostgreSQL** | db.t4g.micro, 20GB | $14 |
| **ElastiCache Redis** | cache.t4g.micro | $12 |
| **ECS Fargate Spot** | 100% Spot for all services | $24 |
| **EFS** | 100GB with IA lifecycle | $30 |
| **ALB** | Standard | $25 |
| **CloudWatch** | Optimized retention | $15 |
| **TOTAL** | | **$172** |

**Cost Notes:**
- Interface Endpoints: $7.30/month base + $0.01/GB data processing
- S3 Gateway Endpoint: FREE
- Higher cost than NAT solutions, but maximum security and compliance

### Production (~$404/month)

**Deploy:** `cdk deploy --all --context environment=prod`

| Service | Configuration | Monthly Cost |
|---------|--------------|--------------|
| **VPC Endpoints** | 7 Interface Endpoints (2 AZ) | $104 |
| **RDS PostgreSQL** | db.t4g.medium Multi-AZ, 100GB | $100 |
| **ElastiCache Redis** | cache.t4g.medium + replica | $60 |
| **ECS Fargate** | 70% Spot + 30% regular | $60 |
| **EFS** | 100GB with IA lifecycle | $30 |
| **ALB** | Standard | $25 |
| **CloudWatch** | Enhanced monitoring | $25 |
| **TOTAL** | | **$404** |

**Production Features:**
- Multi-AZ VPC Endpoints for high availability
- Multi-AZ RDS with automated backups
- Redis replication across availability zones
- Mixed Spot/Regular Fargate for reliability
- Enhanced CloudWatch monitoring

**See [COST_OPTIMIZATION.md](./COST_OPTIMIZATION.md) for detailed analysis.**

---

## 🚀 Deployment

### Prerequisites

- AWS CLI configured (`aws configure`)
- AWS CDK CLI installed (`npm install -g aws-cdk`)
- uv package manager (already installed for this project)
- Docker for building images

### Complete Deployment

```bash
# 1. Bootstrap CDK (one-time per account/region)
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export AWS_REGION=us-east-1

uv run --package infra-cdk --directory infra/cdk \
  cdk bootstrap aws://$AWS_ACCOUNT_ID/$AWS_REGION

# 2. Create alias for convenience
alias cdk='uv run --package infra-cdk --directory infra/cdk cdk'

# 3. Build and push container images
aws ecr get-login-password --region $AWS_REGION | \
  docker login --username AWS --password-stdin \
  $AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com

for SERVICE in api worker ui; do
  docker build -f infra/docker/Dockerfile.${SERVICE} -t energyplus-${SERVICE} .
  docker tag energyplus-${SERVICE}:latest \
    $AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/energyplus/${SERVICE}:dev
  docker push $AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/energyplus/${SERVICE}:dev
done

# 4. Deploy infrastructure
# Development
cdk deploy --all

# OR Production
cdk deploy --all --context environment=prod

# 5. Run database migrations
# (See DEPLOYMENT.md for migration commands)
```

**See [DEPLOYMENT.md](./DEPLOYMENT.md) for step-by-step instructions.**

---

## 🔧 Development

### Running CDK Commands

All CDK commands must be run from project root using uv:

```bash
# Create alias (recommended)
alias cdk='uv run --package infra-cdk --directory infra/cdk cdk'

# OR use full command
uv run --package infra-cdk --directory infra/cdk cdk <command>
```

### Common Commands

```bash
# List all stacks
cdk list

# Synthesize CloudFormation (dry-run)
cdk synth energyplus-dev-network

# Show differences before deploying
cdk diff energyplus-dev-compute

# Deploy specific stack
cdk deploy energyplus-dev-compute

# Deploy all stacks
cdk deploy --all

# Destroy all stacks (WARNING: deletes everything!)
cdk destroy --all
```

### Context Parameters

Customize deployment with context parameters:

```bash
# Deploy to production
cdk deploy --all --context environment=prod

# Set alarm email
cdk deploy --all --context alarm_email=ops@example.com

# Set platform architecture (arm64 or amd64)
# Default is arm64 for cost savings with Graviton instances
cdk deploy --all --context platform=amd64

# Combine multiple contexts
cdk deploy --all \
  --context environment=prod \
  --context platform=amd64 \
  --context alarm_email=ops@example.com
```

**Available Context Parameters:**

| Parameter | Default | Options | Description |
|-----------|---------|---------|-------------|
| `environment` | `dev` | `dev`, `prod` | Deployment environment |
| `platform` | `arm64` | `arm64`, `amd64` | Docker/ECS CPU architecture. Automatically configures EnergyPlus build for worker service |
| `alarm_email` | - | Any email | Email for CloudWatch alarms |
| `use_prebuilt_images` | `false` | `true`, `false` | Use pre-built ECR images vs build from source |

---

## 🎛️ Architecture Features

### 1. VPC Endpoints (PrivateLink)

**Security:** Maximum - all traffic stays within AWS network

- **Interface Endpoints:** 7 endpoints for AWS services
  - Cost: $7.30/month each + $0.01/GB data processing
  - Private DNS enabled for seamless integration
  - Security groups control access

- **Gateway Endpoint:** S3 (FREE!)
  - Required for ECR image layer storage
  - No additional cost
  - Automatic routing via VPC route tables

**Benefits:**
- ✅ Complete network isolation
- ✅ No exposure to internet
- ✅ Better compliance (HIPAA, PCI-DSS, FedRAMP)
- ✅ Lower latency (AWS backbone network)
- ✅ No NAT gateway bandwidth limits

### 2. Fargate Spot (70% Cost Savings)

**Automatically enabled** for appropriate workloads:

- **Dev:** 100% Spot for API and Workers
- **Prod:** 70% Spot + 30% Fargate for Workers, Regular for API

Workers gracefully handle interruptions (Celery task retry).

### 3. Right-Sized Instances

**Development:**
- RDS: db.t4g.micro (2 vCPU, 1GB RAM, 20GB storage)
- Redis: cache.t4g.micro (2 vCPU, 512MB RAM)
- ECS: ARM64 Graviton2 (cost-optimized)

**Production:**
- RDS: db.t4g.medium Multi-AZ (2 vCPU, 4GB RAM, 100GB storage)
- Redis: cache.t4g.medium + replica (2 vCPU, 3.2GB RAM)
- ECS: ARM64 Graviton2 with mixed capacity

### 4. Storage Optimization

- EFS lifecycle policy: Move to IA after 30 days (50% savings)
- ECR lifecycle: Delete untagged images after 1 day
- RDS: 20GB dev, 100GB prod (auto-scales)
- CloudWatch: 1-month log retention

---

## 📊 Monitoring

### CloudWatch Dashboard

After deploying monitoring stack:

```bash
# Get dashboard URL
cdk deploy energyplus-dev-monitoring --outputs-file outputs.json
cat outputs.json | grep DashboardURL
```

### Key Metrics

- **ALB:** Request count, latency, 5XX errors
- **ECS:** CPU/memory per service, Spot interruptions
- **RDS:** CPU, connections, storage, burst credits
- **Redis:** Memory, evictions, connections
- **VPC Endpoints:** Bytes processed, packets dropped

### Alarms

Configure email notifications:

```bash
cdk deploy --all --context alarm_email=ops@example.com
```

Alarms trigger on:
- ALB latency > 2s
- ALB 5XX rate > 10/minute
- ECS CPU/memory > 80%
- RDS CPU > 80%
- RDS storage < 10GB

---

## 🔒 Security

- ✅ **Complete network isolation** - No internet access from private subnets
- ✅ **VPC Endpoints** - All AWS traffic via PrivateLink
- ✅ **Encryption** - All data encrypted at rest and in transit
- ✅ **Secrets Manager** - No hardcoded credentials
- ✅ **IAM roles** - Fine-grained permissions for ECS tasks
- ✅ **Security groups** - Least privilege network access
- ✅ **Private DNS** - Endpoint resolution within VPC only

---

## 📚 Documentation

- **[DEPLOYMENT.md](./DEPLOYMENT.md)** - Step-by-step deployment guide
- **[COST_OPTIMIZATION.md](./COST_OPTIMIZATION.md)** - Detailed cost analysis
- **[SUMMARY.md](./SUMMARY.md)** - Executive summary
- **[CDK Documentation](https://docs.aws.amazon.com/cdk/)** - Official AWS CDK docs
- **[VPC Endpoints](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints.html)** - AWS PrivateLink documentation

---

## 🧹 Cleanup

To delete all resources:

```bash
# WARNING: This deletes everything!
cdk destroy --all

# Confirm each stack
# Type 'y' when prompted
```

**Note:** RDS and EFS may create final snapshots based on RemovalPolicy.

---

## 🆘 Troubleshooting

### VPC Endpoint Connectivity Issues

```bash
# Check VPC Endpoints status
aws ec2 describe-vpc-endpoints \
  --filters "Name=vpc-id,Values=<VPC_ID>" \
  --query 'VpcEndpoints[*].[VpcEndpointId,ServiceName,State]'

# Verify DNS resolution
nslookup ecr.dkr.region.vpce.amazonaws.com

# Check security group rules
aws ec2 describe-security-groups \
  --filters "Name=group-name,Values=*VPCEndpoint*"
```

### ECS Tasks Not Starting

```bash
# Check task failures
aws ecs describe-tasks \
  --cluster energyplus-dev \
  --tasks $(aws ecs list-tasks --cluster energyplus-dev --query 'taskArns[0]' --output text)

# Common issues:
# - ECR image pull failures → Check ECR VPC Endpoints
# - Secrets access failures → Check Secrets Manager VPC Endpoint
# - EFS mount failures → Check EFS security groups
```

### Fargate Spot Interruptions

```bash
# Check service events
aws ecs describe-services \
  --cluster energyplus-dev \
  --services energyplus-dev-worker

# Monitor interruption rate
# See COST_OPTIMIZATION.md for CloudWatch queries
```

### Database Performance

```bash
# Check CPU credits (T4g burstable)
aws cloudwatch get-metric-statistics \
  --namespace AWS/RDS \
  --metric-name CPUCreditBalance \
  --dimensions Name=DBInstanceIdentifier,Value=energyplus-dev-database \
  --start-time $(date -u -d '1 hour ago' +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date -u +%Y-%m-%dT%H:%M:%S) \
  --period 300 \
  --statistics Average
```

---

## 🎓 Additional Resources

- [AWS PrivateLink](https://aws.amazon.com/privatelink/)
- [VPC Endpoints](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints.html)
- [AWS Fargate Spot Best Practices](https://docs.aws.amazon.com/AmazonECS/latest/bestpracticesguide/capacity-fargate-spot.html)
- [RDS T4g Instance Performance](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_RDS_T4g.html)
- [EFS Lifecycle Management](https://docs.aws.amazon.com/efs/latest/ug/lifecycle-management-efs.html)

---

## ✅ Summary

This CDK infrastructure provides:

- ✅ **Maximum security** with VPC Endpoints (zero internet access)
- ✅ **Production-ready** architecture with HA option
- ✅ **Fully managed** via AWS CDK (Infrastructure as Code)
- ✅ **Auto-scaling** for compute resources
- ✅ **Monitoring** with CloudWatch dashboards and alarms
- ✅ **Cost-optimized** with right-sized instances and Fargate Spot
- ✅ **Compliance-ready** for HIPAA, PCI-DSS, FedRAMP
- ✅ **uv workspace** integration for seamless development

**Get started:** See [DEPLOYMENT.md](./DEPLOYMENT.md) 🚀
