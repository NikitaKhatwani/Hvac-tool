# AWS Cost Optimization Guide

This document describes the cost structure and optimization strategies for the EnergyPlus CDK infrastructure using VPC Endpoints.

## 💰 Cost Comparison

### Architecture: VPC Endpoints (PrivateLink)

**Security-First Approach** - Complete network isolation via AWS PrivateLink

| Service | Development | Production | Notes |
|---------|------------|------------|-------|
| **VPC Endpoints** | $52 | $104 | 7 Interface @ $7.30/ea |
| **RDS PostgreSQL** | $14 | $100 | t4g.micro → t4g.medium Multi-AZ |
| **ElastiCache Redis** | $12 | $60 | t4g.micro → t4g.medium + replica |
| **ECS Fargate Spot** | $24 | $60 | 100% Spot → 70% Spot + 30% regular |
| **EFS** | $30 | $30 | 100GB with IA lifecycle |
| **ALB** | $25 | $25 | Standard |
| **CloudWatch** | $15 | $25 | Optimized → Enhanced |
| **TOTAL** | **$172** | **$404** | |

## 🎯 Architecture Benefits

### Why VPC Endpoints?

**Security Benefits:**
- ✅ **Zero internet access** - Complete network isolation
- ✅ **No NAT required** - Eliminates NAT attack surface
- ✅ **Compliance-ready** - HIPAA, PCI-DSS, FedRAMP compatible
- ✅ **Private traffic** - All AWS API calls stay within AWS network
- ✅ **Lower latency** - Uses AWS backbone network

**Operational Benefits:**
- ✅ **No bandwidth limits** - No NAT Gateway bandwidth constraints
- ✅ **Highly available** - Multi-AZ by default in production
- ✅ **Managed service** - AWS manages endpoint infrastructure
- ✅ **Private DNS** - Seamless integration with existing AWS SDKs

**Trade-offs:**
- ⚠️ **Higher base cost** - $52/month for dev vs $3-45 for NAT solutions
- ⚠️ **Pay per endpoint** - Each AWS service requires separate endpoint
- ⚠️ **No internet access** - Cannot reach external APIs (by design)

## 📊 Detailed Cost Breakdown

### Development Environment (~$172/month)

**VPC Endpoints - $52/month**
- 7 Interface Endpoints @ $7.30/month each
- Data processing: $0.01/GB (typically <$1/month for dev)
- 1 S3 Gateway Endpoint: FREE

**RDS PostgreSQL - $14/month**
- Instance: db.t4g.micro (2 vCPU, 1GB RAM)
- Storage: 20GB GP3 @ $0.115/GB = $2.30/month
- Total: ~$11.70 (instance) + $2.30 (storage) = $14/month

**ElastiCache Redis - $12/month**
- Instance: cache.t4g.micro (2 vCPU, 512MB RAM)
- Single node (no replication)
- ~$0.016/hour × 730 hours = $12/month

**ECS Fargate Spot - $24/month**
- API: 1 task × 0.5 vCPU, 1GB RAM (100% Spot)
  - ~$4/month
- Worker: 1 task × 2 vCPU, 4GB RAM (100% Spot)
  - ~$16/month
- UI: 1 task × 0.25 vCPU, 0.5GB RAM
  - ~$4/month
- Spot pricing: 70% discount vs regular Fargate

**EFS - $30/month**
- Standard storage: 30GB @ $0.30/GB = $9/month
- IA storage: 70GB @ $0.025/GB = $1.75/month
- Lifecycle policy moves files to IA after 30 days
- ~$10-30/month depending on usage

**Application Load Balancer - $25/month**
- ALB: $0.0225/hour × 730 hours = $16.43/month
- LCU (Load Balancer Capacity Units): ~$8/month
- Total: ~$25/month

**CloudWatch - $15/month**
- Logs: 1GB ingestion + 1 month retention = $5/month
- Metrics: Standard metrics = $5/month
- Alarms: 10 alarms @ $0.10 = $1/month
- Dashboards: 3 dashboards = $9/month

### Production Environment (~$404/month)

**VPC Endpoints - $104/month**
- 7 Interface Endpoints × 2 AZs @ $7.30/month each = $102.20/month
- Data processing: $0.01/GB (~$2/month for prod traffic)
- 1 S3 Gateway Endpoint: FREE

**RDS PostgreSQL - $100/month**
- Instance: db.t4g.medium Multi-AZ (2 vCPU, 4GB RAM)
- Storage: 100GB GP3 Multi-AZ @ $0.23/GB = $23/month
- Backups: 7 days = ~$7/month
- Total: ~$70 (instance) + $23 (storage) + $7 (backups) = $100/month

**ElastiCache Redis - $60/month**
- Instance: cache.t4g.medium (2 vCPU, 3.2GB RAM)
- 2 nodes (1 primary + 1 replica)
- ~$0.068/hour × 730 hours × 2 = $60/month

**ECS Fargate - $60/month**
- API: 2 tasks × 0.5 vCPU, 1GB RAM (regular Fargate)
  - ~$16/month
- Worker: 2 tasks × 2 vCPU, 4GB RAM (70% Spot + 30% regular)
  - Spot: ~$22/month, Regular: ~$14/month
- UI: 1 task × 0.25 vCPU, 0.5GB RAM
  - ~$8/month
- Total: ~$60/month

**Other Services** (same as dev):
- EFS: $30/month
- ALB: $25/month
- CloudWatch: $25/month (enhanced monitoring)

## 🔍 Cost Optimization Strategies

### 1. VPC Endpoint Optimization

**Only deploy required endpoints:**
```python
# Minimum endpoints for ECS Fargate:
# - ECR API + ECR Docker (for container images)
# - ECS + ECS Agent + ECS Telemetry (for orchestration)
# - CloudWatch Logs (for logging)
# - Secrets Manager (for credentials)
# - S3 Gateway (FREE, for ECR layers)
```

**Consolidate services when possible:**
- Use S3 Gateway endpoint (FREE) instead of S3 Interface endpoint ($7.30/month)
- Consider CloudWatch vs CloudWatch Logs endpoint if both needed
- Evaluate if all endpoints are used regularly

### 2. Fargate Spot (Saves 70%)

**Automatically enabled** for appropriate workloads:

- **Dev:** 100% Spot for all services
- **Prod:** 70% Spot + 30% regular for workers

**Spot interruption handling:**
```python
# Celery workers automatically retry tasks
app.conf.task_acks_late = True
app.conf.worker_prefetch_multiplier = 1
```

### 3. Right-Sized Instances

**Start small, scale up:**
- Begin with t4g.micro instances
- Monitor CPU credits and utilization
- Upgrade only when consistently hitting limits

**T4g Burstable Performance:**
- Accumulates CPU credits during idle periods
- Bursts to 100% CPU when needed
- Perfect for dev/staging with variable load

### 4. Storage Lifecycle Policies

**EFS Lifecycle Management:**
```python
# Automatically moves files to Infrequent Access
lifecycle_policy=efs.LifecyclePolicy.AFTER_30_DAYS
```

**ECR Image Cleanup:**
```python
# Delete untagged images after 1 day
ecr.LifecycleRule(
    max_image_age=Duration.days(1),
    tag_status=ecr.TagStatus.UNTAGGED,
)
```

## 📈 Cost Monitoring

### Set Up AWS Budgets

```bash
# Create monthly budget with alerts
cat > budget.json <<EOF
{
  "BudgetLimit": {
    "Amount": "200",
    "Unit": "USD"
  },
  "BudgetName": "EnergyPlus-Dev-Monthly",
  "BudgetType": "COST",
  "CostTypes": {
    "IncludeTax": true,
    "IncludeSubscription": true,
    "UseBlended": false
  },
  "TimeUnit": "MONTHLY"
}
EOF

aws budgets create-budget \
  --account-id $AWS_ACCOUNT_ID \
  --budget file://budget.json \
  --notifications-with-subscribers file://notifications.json
```

### Monitor VPC Endpoint Costs

```bash
# Get VPC Endpoint data processing costs
aws cloudwatch get-metric-statistics \
  --namespace AWS/PrivateLinkEndpoints \
  --metric-name BytesProcessed \
  --dimensions Name=VpcEndpointId,Value=<ENDPOINT_ID> \
  --start-time $(date -u -d '1 month ago' +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date -u +%Y-%m-%dT%H:%M:%S) \
  --period 86400 \
  --statistics Sum
```

### Monitor Fargate Spot Savings

```bash
# Check Spot vs On-Demand usage
aws ce get-cost-and-usage \
  --time-period Start=$(date -d '1 month ago' +%Y-%m-01),End=$(date +%Y-%m-01) \
  --granularity MONTHLY \
  --metrics BlendedCost \
  --filter file://<(cat <<EOF
{
  "Dimensions": {
    "Key": "USAGE_TYPE_GROUP",
    "Values": ["Fargate: Running Tasks"]
  }
}
EOF
)
```

## 🛠️ Troubleshooting

### VPC Endpoint Issues

**Problem:** ECS tasks fail to pull images from ECR

```bash
# Check VPC Endpoints are available
aws ec2 describe-vpc-endpoints \
  --filters "Name=vpc-id,Values=<VPC_ID>" \
  --query 'VpcEndpoints[*].[VpcEndpointId,ServiceName,State]' \
  --output table

# Verify security group allows HTTPS from ECS tasks
aws ec2 describe-security-groups \
  --group-ids <ENDPOINT_SG_ID> \
  --query 'SecurityGroups[0].IpPermissions'
```

**Solution:** Ensure VPC Endpoint security group allows HTTPS (port 443) from ECS security group

**Problem:** Tasks cannot access Secrets Manager

```bash
# Check Secrets Manager VPC Endpoint
aws ec2 describe-vpc-endpoints \
  --filters \
    "Name=vpc-id,Values=<VPC_ID>" \
    "Name=service-name,Values=*secretsmanager*"

# Test DNS resolution from within VPC
nslookup secretsmanager.us-east-1.amazonaws.com
```

**Solution:** Verify Secrets Manager endpoint exists and private DNS is enabled

### Cost Spikes

**Problem:** Unexpected cost increase

```bash
# Identify cost by service
aws ce get-cost-and-usage \
  --time-period Start=$(date -d '7 days ago' +%Y-%m-%d),End=$(date +%Y-%m-%d) \
  --granularity DAILY \
  --metrics BlendedCost \
  --group-by Type=SERVICE

# Check for resource anomalies
aws ce get-anomalies \
  --date-interval Start=$(date -d '30 days ago' +%Y-%m-%d),End=$(date +%Y-%m-%d)
```

**Common causes:**
- VPC Endpoint data processing (unusual traffic patterns)
- Fargate Spot unavailability (falling back to regular Fargate)
- RDS storage auto-scaling triggered
- EFS standard storage not moving to IA
- Increased CloudWatch log ingestion

### Performance Issues

**Problem:** RDS running out of CPU credits

```bash
# Check CPU credit balance
aws cloudwatch get-metric-statistics \
  --namespace AWS/RDS \
  --metric-name CPUCreditBalance \
  --dimensions Name=DBInstanceIdentifier,Value=energyplus-dev-database \
  --start-time $(date -u -d '24 hours ago' +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date -u +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Average,Minimum
```

**Solution:** Upgrade to t4g.small (more baseline CPU) or t4g.medium (unlimited mode available)

**Problem:** Redis memory pressure

```bash
# Check evictions
aws cloudwatch get-metric-statistics \
  --namespace AWS/ElastiCache \
  --metric-name Evictions \
  --dimensions Name=CacheClusterId,Value=energyplus-dev \
  --start-time $(date -u -d '24 hours ago' +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date -u +%Y-%m-%dT%H:%M:%S) \
  --period 3600 \
  --statistics Sum
```

**Solution:**
- Upgrade to cache.t4g.small (1.5GB RAM)
- Reduce Celery result expiry time
- Enable task_ignore_result for background tasks

## 💡 Additional Savings

### Reserved Instances (After 3-6 months)

Once workload is stable, purchase Reserved Instances:

**RDS Reserved Instances:**
- 1-year term: 35% savings
- 3-year term: 56% savings
- Partial upfront: best balance

```bash
# Find available RDS reserved instances
aws rds describe-reserved-db-instances-offerings \
  --db-instance-class db.t4g.micro \
  --duration 31536000 \
  --offering-type "Partial Upfront"
```

**ElastiCache Reserved Instances:**
- 1-year term: 35% savings
- 3-year term: 56% savings

```bash
# Find available ElastiCache reserved instances
aws elasticache describe-reserved-cache-nodes-offerings \
  --cache-node-type cache.t4g.micro \
  --duration 31536000 \
  --offering-type "Partial Upfront"
```

### Savings Plans

**Compute Savings Plans:**
- Covers ECS Fargate, EC2, Lambda
- 1-year: 17% savings
- 3-year: 50% savings
- More flexible than Reserved Instances

```bash
# Estimate savings
aws ce get-savings-plans-purchase-recommendation \
  --savings-plans-type COMPUTE_SP \
  --term-in-years ONE_YEAR \
  --payment-option PARTIAL_UPFRONT
```

### Right-Sizing Recommendations

```bash
# Get AWS Cost Explorer right-sizing recommendations
aws ce get-rightsizing-recommendation \
  --service "Amazon RDS" \
  --page-size 100
```

## 📋 Cost Optimization Checklist

Before deploying to production:

- [ ] Review VPC Endpoint usage - remove unused endpoints
- [ ] Set up AWS Budgets with email alerts
- [ ] Enable AWS Cost Anomaly Detection
- [ ] Configure EFS lifecycle policy (30-day IA)
- [ ] Review ECR image lifecycle rules
- [ ] Optimize CloudWatch log retention (1 month for dev, 3-6 months for prod)
- [ ] Tag all resources for cost allocation
- [ ] Set up CloudWatch dashboard for cost metrics
- [ ] Review Fargate task sizing (CPU/memory)
- [ ] Consider Reserved Instances after 3-6 months

After 3 months of stable usage:

- [ ] Analyze Reserved Instance opportunities (RDS, Redis)
- [ ] Evaluate Compute Savings Plans
- [ ] Review and optimize unused resources
- [ ] Audit VPC Endpoint data transfer patterns
- [ ] Consider EFS provisioned throughput vs elastic

## 🎓 Resources

- [AWS PrivateLink Pricing](https://aws.amazon.com/privatelink/pricing/)
- [VPC Endpoints Best Practices](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints-best-practices.html)
- [Fargate Spot Best Practices](https://docs.aws.amazon.com/AmazonECS/latest/bestpracticesguide/capacity-fargate-spot.html)
- [AWS Cost Optimization](https://aws.amazon.com/pricing/cost-optimization/)
- [RDS T4g Performance](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_RDS_T4g.html)

---

**Questions?** See the [Troubleshooting](#troubleshooting) section or open an issue.
