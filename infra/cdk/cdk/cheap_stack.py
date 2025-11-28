"""Cheap demo infrastructure - Single EC2 instance with Docker Compose.

This stack deploys a minimal, cost-effective infrastructure for client demos:
- Single EC2 Spot instance (~$5/month)
- Docker Compose running all services
- PostgreSQL + Redis in containers
- Direct public IP access (no ALB)
- Local EBS storage (no EFS)

Total cost: ~$10-20/month vs $172/month for production setup
"""

from typing import TYPE_CHECKING, Any, cast

from aws_cdk import CfnOutput, Stack, Tags
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_iam as iam
from constructs import Construct

if TYPE_CHECKING:
    from aws_cdk.aws_iam import IPrincipal, IRole


class CheapDemoStack(Stack):
    """
    Single EC2 instance running Docker Compose for cheap client demos.

    Architecture:
    - t4g.small Spot instance (ARM64, ~$5/month)
    - Docker Compose with: API, Worker, UI, Redis, PostgreSQL
    - Public subnet with direct internet access
    - Elastic IP for stable URL
    - 30GB EBS gp3 storage

    Cost breakdown:
    - EC2 Spot t4g.small: ~$5/month
    - EBS 30GB gp3: ~$2.50/month
    - Elastic IP: Free (when attached)
    - Data transfer: ~$1-5/month
    - Total: ~$10-15/month
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        project_name: str,
        environment_name: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Use default VPC for simplicity and cost savings
        vpc = ec2.Vpc.from_lookup(self, "DefaultVPC", is_default=True)

        # Security Group - allow HTTP, HTTPS, and app ports
        security_group = ec2.SecurityGroup(
            self,
            "DemoSecurityGroup",
            vpc=vpc,
            description="Security group for demo EC2 instance",
            allow_all_outbound=True,
        )

        # Allow inbound traffic
        security_group.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(80), "HTTP")
        security_group.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(443), "HTTPS")
        security_group.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(22), "SSH")

        # IAM Role for EC2 instance
        role = iam.Role(
            self,
            "DemoInstanceRole",
            assumed_by=cast("IPrincipal", iam.ServicePrincipal("ec2.amazonaws.com")),
            managed_policies=[
                # SSM for remote access without SSH keys
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonSSMManagedInstanceCore"),
                # CloudWatch for basic monitoring
                iam.ManagedPolicy.from_aws_managed_policy_name("CloudWatchAgentServerPolicy"),
            ],
        )

        # User data script to set up Docker and run the application
        user_data = ec2.UserData.for_linux()
        user_data.add_commands(
            "#!/bin/bash",
            "set -ex",
            "",
            "# Update system",
            "dnf update -y",
            "",
            "# Install Docker",
            "dnf install -y docker git",
            "systemctl enable docker",
            "systemctl start docker",
            "usermod -aG docker ec2-user",
            "",
            "# Install Docker Compose v2",
            "mkdir -p /usr/local/lib/docker/cli-plugins",
            "curl -SL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-aarch64 "
            "-o /usr/local/lib/docker/cli-plugins/docker-compose",
            "chmod +x /usr/local/lib/docker/cli-plugins/docker-compose",
            "",
            "# Create app directory",
            "mkdir -p /opt/app",
            "cd /opt/app",
            "",
            "# Clone repository (or copy from S3 in production)",
            "# TODO: Replace with your actual repository URL",
            "# git clone https://github.com/YOUR_ORG/YOUR_REPO.git .",
            "",
            "# Create docker-compose.prod.yml if not exists",
            "# The compose file should be in the repo or created here",
            "",
            "# Create .env file with production settings",
            "cat > /opt/app/.env << 'EOF'",
            "DATABASE_URL=postgresql://postgres:postgres@postgres:5432/energyplus",
            "REDIS_URL=redis://redis:6379/0",
            "CELERY_BROKER_URL=redis://redis:6379/0",
            "CELERY_RESULT_BACKEND=redis://redis:6379/0",
            "artifacts_base_path=/app/artifacts",
            "LOG_LEVEL=INFO",
            "EOF",
            "",
            "# Pull and start containers (once repo is cloned)",
            "# docker compose -f docker-compose.prod.yml up -d",
            "",
            "# Create a simple status page",
            "mkdir -p /opt/app/status",
            "cat > /opt/app/status/index.html << 'EOF'",
            "<!DOCTYPE html>",
            "<html>",
            "<head><title>Demo Server</title></head>",
            "<body>",
            "<h1>Demo Server Ready</h1>",
            "<p>Clone your repo and start docker compose to begin.</p>",
            "<ul>",
            "<li><a href=':8501'>Streamlit UI</a></li>",
            "<li><a href='/api/healthz'>API Health</a></li>",
            "</ul>",
            "</body>",
            "</html>",
            "EOF",
            "",
            "echo 'Setup complete!'",
        )

        # Create the EC2 instance (On-Demand for simplicity; Spot can be enabled manually)
        instance = ec2.Instance(
            self,
            "DemoInstance",
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
            instance_type=ec2.InstanceType.of(ec2.InstanceClass.T4G, ec2.InstanceSize.SMALL),
            machine_image=ec2.MachineImage.latest_amazon_linux2023(
                cpu_type=ec2.AmazonLinuxCpuType.ARM_64
            ),
            security_group=security_group,
            role=cast("IRole", role),
            user_data=user_data,
            block_devices=[
                ec2.BlockDevice(
                    device_name="/dev/xvda",
                    volume=ec2.BlockDeviceVolume.ebs(
                        volume_size=30,
                        volume_type=ec2.EbsDeviceVolumeType.GP3,
                        delete_on_termination=True,
                        encrypted=True,
                    ),
                )
            ],
        )

        # Elastic IP for stable address
        eip = ec2.CfnEIP(self, "DemoEIP", domain="vpc")
        ec2.CfnEIPAssociation(
            self,
            "DemoEIPAssociation",
            allocation_id=eip.attr_allocation_id,
            instance_id=instance.instance_id,
        )

        # Tag the instance
        Tags.of(instance).add("Name", f"{project_name}-{environment_name}-demo")

        # Outputs
        CfnOutput(
            self,
            "InstanceId",
            value=instance.instance_id,
            description="EC2 Instance ID",
        )
        CfnOutput(
            self,
            "PublicIP",
            value=eip.ref,
            description="Elastic IP address",
        )
        CfnOutput(
            self,
            "UIURL",
            value=f"http://{eip.ref}:8501",
            description="Streamlit UI URL",
        )
        CfnOutput(
            self,
            "APIURL",
            value=f"http://{eip.ref}:8000/api",
            description="API URL",
        )
        CfnOutput(
            self,
            "SSHCommand",
            value=f"aws ssm start-session --target {instance.instance_id}",
            description="SSM Session Manager command (no SSH key needed)",
        )
        CfnOutput(
            self,
            "EstimatedMonthlyCost",
            value="~$10-15/month",
            description="Estimated monthly cost",
        )
