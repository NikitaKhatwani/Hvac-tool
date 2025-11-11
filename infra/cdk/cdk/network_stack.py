"""Network infrastructure stack - VPC, subnets, VPC endpoints, security groups.

Security-First Architecture:
- Uses VPC Endpoints (AWS PrivateLink) instead of NAT Gateway/Instance
- Complete network isolation - no internet access from private subnets
- All AWS service traffic stays within AWS network
- Better security, compliance, and performance
"""

from typing import Any

from aws_cdk import CfnOutput, Stack
from aws_cdk import aws_ec2 as ec2
from constructs import Construct


class NetworkStack(Stack):
    """
    Creates VPC with VPC Endpoints for complete network isolation.

    Architecture:
    - 2 Availability Zones
    - 2 Public subnets (for ALB only)
    - 2 Private ISOLATED subnets (no internet route - uses VPC Endpoints)
    - 7 Interface VPC Endpoints (ECR, ECS, Logs, Secrets Manager)
    - 1 Gateway VPC Endpoint (S3 - FREE)
    - Security groups for all components

    Cost: ~$52/month for dev (1 AZ), ~$104/month for prod (2 AZ)
    Security: Maximum - all traffic stays within AWS network
    """

    def __init__(
        self: "NetworkStack",
        scope: Construct,
        construct_id: str,
        project_name: str,
        environment_name: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # VPC with isolated private subnets (no NAT)
        self.vpc = ec2.Vpc(
            self,
            "VPC",
            vpc_name=f"{project_name}-{environment_name}",
            max_azs=2,
            nat_gateways=0,  # No NAT - using VPC Endpoints instead
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    subnet_type=ec2.SubnetType.PUBLIC,
                    name="Public",
                    cidr_mask=24,
                ),
                ec2.SubnetConfiguration(
                    subnet_type=ec2.SubnetType.PRIVATE_ISOLATED,  # No internet access
                    name="Private",
                    cidr_mask=24,
                ),
            ],
            enable_dns_hostnames=True,
            enable_dns_support=True,
        )

        # Security Group for VPC Endpoints
        vpc_endpoint_sg = ec2.SecurityGroup(
            self,
            "VPCEndpointSecurityGroup",
            vpc=self.vpc,
            description="Security group for VPC Endpoints",
            allow_all_outbound=False,
        )

        # Security Group for ECS tasks (needed before we can configure endpoint SG)
        self.ecs_security_group = ec2.SecurityGroup(
            self,
            "ECSSecurityGroup",
            vpc=self.vpc,
            description="Security group for ECS tasks",
            allow_all_outbound=True,
        )

        # Allow HTTPS from ECS tasks to VPC Endpoints
        vpc_endpoint_sg.add_ingress_rule(
            self.ecs_security_group,
            ec2.Port.tcp(443),
            "Allow HTTPS from ECS tasks",
        )

        # Add VPC Endpoints for AWS services
        # These replace NAT Gateway by allowing private subnet resources to access AWS services

        # 1. ECR API - For Docker registry authentication
        self.vpc.add_interface_endpoint(
            "ECRApiEndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.ECR,
            subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[vpc_endpoint_sg],
            private_dns_enabled=True,
        )

        # 2. ECR DKR - For Docker image pulls
        self.vpc.add_interface_endpoint(
            "ECRDkrEndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.ECR_DOCKER,
            subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[vpc_endpoint_sg],
            private_dns_enabled=True,
        )

        # 3. CloudWatch Logs - For container logging
        self.vpc.add_interface_endpoint(
            "LogsEndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.CLOUDWATCH_LOGS,
            subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[vpc_endpoint_sg],
            private_dns_enabled=True,
        )

        # 4. ECS - For task orchestration and API calls
        self.vpc.add_interface_endpoint(
            "ECSEndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.ECS,
            subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[vpc_endpoint_sg],
            private_dns_enabled=True,
        )

        # 5. ECS Agent - For Fargate task agent communication
        self.vpc.add_interface_endpoint(
            "ECSAgentEndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.ECS_AGENT,
            subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[vpc_endpoint_sg],
            private_dns_enabled=True,
        )

        # 6. ECS Telemetry - For ECS telemetry and monitoring
        self.vpc.add_interface_endpoint(
            "ECSTelemetryEndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.ECS_TELEMETRY,
            subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[vpc_endpoint_sg],
            private_dns_enabled=True,
        )

        # 7. Secrets Manager - For database credentials
        self.vpc.add_interface_endpoint(
            "SecretsManagerEndpoint",
            service=ec2.InterfaceVpcEndpointAwsService.SECRETS_MANAGER,
            subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[vpc_endpoint_sg],
            private_dns_enabled=True,
        )

        # 8. S3 Gateway Endpoint - For ECR image layers (FREE!)
        self.vpc.add_gateway_endpoint(
            "S3Endpoint",
            service=ec2.GatewayVpcEndpointAwsService.S3,
            subnets=[ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED)],
        )

        # Security Group for ALB (public-facing)
        self.alb_security_group = ec2.SecurityGroup(
            self,
            "ALBSecurityGroup",
            vpc=self.vpc,
            description="Security group for Application Load Balancer",
            allow_all_outbound=True,
        )
        self.alb_security_group.add_ingress_rule(
            ec2.Peer.any_ipv4(), ec2.Port.tcp(80), "Allow HTTP from anywhere"
        )
        self.alb_security_group.add_ingress_rule(
            ec2.Peer.any_ipv4(), ec2.Port.tcp(443), "Allow HTTPS from anywhere"
        )

        # Configure ECS security group (already created above)
        # Allow traffic from ALB to ECS tasks
        self.ecs_security_group.add_ingress_rule(
            self.alb_security_group, ec2.Port.tcp(8000), "Allow API traffic from ALB"
        )
        self.ecs_security_group.add_ingress_rule(
            self.alb_security_group, ec2.Port.tcp(8501), "Allow UI traffic from ALB"
        )

        # Security Group for RDS
        self.rds_security_group = ec2.SecurityGroup(
            self,
            "RDSSecurityGroup",
            vpc=self.vpc,
            description="Security group for RDS PostgreSQL",
            allow_all_outbound=False,
        )
        self.rds_security_group.add_ingress_rule(
            self.ecs_security_group, ec2.Port.tcp(5432), "Allow PostgreSQL from ECS tasks"
        )

        # Security Group for ElastiCache Redis
        self.redis_security_group = ec2.SecurityGroup(
            self,
            "RedisSecurityGroup",
            vpc=self.vpc,
            description="Security group for ElastiCache Redis",
            allow_all_outbound=False,
        )
        self.redis_security_group.add_ingress_rule(
            self.ecs_security_group, ec2.Port.tcp(6379), "Allow Redis from ECS tasks"
        )

        # Security Group for EFS
        self.efs_security_group = ec2.SecurityGroup(
            self,
            "EFSSecurityGroup",
            vpc=self.vpc,
            description="Security group for EFS file system",
            allow_all_outbound=False,
        )
        self.efs_security_group.add_ingress_rule(
            self.ecs_security_group, ec2.Port.tcp(2049), "Allow NFS from ECS tasks"
        )

        # Outputs
        CfnOutput(
            self,
            "VPCId",
            value=self.vpc.vpc_id,
            description="VPC ID",
            export_name=f"{project_name}-{environment_name}-vpc-id",
        )
        CfnOutput(self, "VPCCidr", value=self.vpc.vpc_cidr_block, description="VPC CIDR block")
        CfnOutput(
            self,
            "NetworkArchitecture",
            value="VPC Endpoints (No NAT)",
            description="Network architecture type",
        )
