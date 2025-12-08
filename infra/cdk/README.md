# Cheap Demo Infrastructure

Minimal AWS infrastructure for client demos. Runs everything on a single EC2 instance.

## Cost: ~$10-15/month

| Component | Cost |
|-----------|------|
| EC2 t4g.small (Spot) | ~$5/month |
| EBS 30GB gp3 | ~$2.50/month |
| Elastic IP | Free (attached) |
| Data transfer | ~$1-5/month |
| **Total** | **~$10-15/month** |

## Architecture

```plain
┌─────────────────────────────────────────┐
│       t4g.small EC2 Spot Instance       │
│              (~$5/month)                │
│                                         │
│  ┌──────────────────────────────────┐   │
│  │         Docker Compose           │   │
│  │                                  │   │
│  │  ┌────┐ ┌────┐ ┌────┐ ┌─────┐   │   │
│  │  │ UI │ │API │ │Work│ │Redis│   │   │
│  │  │8501│ │8000│ │ er │ │6379 │   │   │
│  │  └────┘ └────┘ └────┘ └─────┘   │   │
│  │            │                     │   │
│  │       ┌────┴────┐               │   │
│  │       │PostgreSQL│               │   │
│  │       │  :5432   │               │   │
│  │       └─────────┘               │   │
│  └──────────────────────────────────┘   │
│                                         │
│         Nginx Reverse Proxy :80         │
└────────────────┬────────────────────────┘
                 │
          Elastic IP (Public)
                 │
            Internet
```

## Quick Start

### Prerequisites

- AWS CLI configured with credentials
- Node.js (for CDK)
- Python 3.11+
- uv package manager

### Deploy

```bash
# From project root
cd infra/cdk

# Install dependencies
uv sync

# Bootstrap CDK (first time only)
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
uv run cdk bootstrap aws://$AWS_ACCOUNT_ID/us-east-1

# Deploy
uv run cdk deploy
```

### After Deployment

0. **Get the instance ID**:

   ```bash
   # Get instance details
   aws ec2 describe-instances \
      --filters "Name=instance-state-name,Values=running" \
      --query "Reservations[*].Instances[*].[InstanceId,PublicIpAddress,Tags[?Key=='Name'].Value|[0],State.Name]" \
      --output table
   ```

1. **Connect to the instance** (SSM or SSH):

   ```bash
   # Using SSM (no SSH key needed)
   aws ssm start-session --target <instance-id>
   sudo su - ec2-user

   # Or SSH (if you have a key pair)
   ssh ec2-user@<elastic-ip>
   ```

2. **Set up Git for private repos** (if needed):

   ```bash
   # Generate SSH key
   ssh-keygen -t ed25519 -C "demo-server" -f ~/.ssh/github -N ""

   # Show public key - add this to GitHub repo as Deploy Key
   cat ~/.ssh/github.pub

   # Configure SSH
   cat >> ~/.ssh/config << 'EOF'
   Host github.com
     IdentityFile ~/.ssh/github
     IdentitiesOnly yes
   EOF

   # Test connection
   ssh -T git@github.com
   ```

3. **Clone the repository**:

   ```bash
   sudo chown -R $(whoami):$(whoami) /opt/app
   cd /opt/app
   git clone git@github.com:YOUR_ORG/YOUR_REPO.git .
   git checkout feature/cheap-infra  # or your branch
   ```

4. **Build and start services**:

   ```bash
   docker compose -f infra/docker/docker-compose.prod.yml up -d --build
   ```

5. **Run database migrations**:

   ```bash
   # Wait for services to be healthy, then run migrations
   docker compose -f infra/docker/docker-compose.prod.yml exec -w /app/migrations api alembic upgrade head
   ```

6. **Seed weather files**:

   ```bash
   docker compose -f infra/docker/docker-compose.prod.yml exec -w /app api python -m scripts.seed_weather
   ```

7. **Access your app**:
   - UI: `http://<elastic-ip>` (port 80 via nginx)
   - API Health: `http://<elastic-ip>/healthz`

> **Note:** The UI works best in Chrome/Firefox. Safari may have compatibility issues.

## Direct Port Access

If you prefer not to use nginx:

- Streamlit UI: `http://<elastic-ip>:8501`
- API: `http://<elastic-ip>:8000`

## Useful Commands

```bash
# View logs
docker compose -f infra/docker/docker-compose.prod.yml logs -f

# Restart services
docker compose -f infra/docker/docker-compose.prod.yml restart

# Stop everything
docker compose -f infra/docker/docker-compose.prod.yml down

# Update and restart
git pull
docker compose -f infra/docker/docker-compose.prod.yml up -d --build
```

## CDK Commands

```bash
# Synthesize CloudFormation template
uv run cdk synth

# Deploy changes
uv run cdk deploy

# Destroy infrastructure
uv run cdk destroy

# View differences
uv run cdk diff
```

## Security Notes

This is a **demo setup**, not production-ready:

- No HTTPS (add with Let's Encrypt/Caddy for production)
- No authentication (add basic auth or OAuth)
- Default database passwords (change in docker-compose)
- SSH port open (restrict to your IP in security group)

For production, consider a full ECS/Fargate setup with:

- VPC endpoints for network isolation
- RDS for managed PostgreSQL
- ALB with HTTPS
- Proper secrets management
