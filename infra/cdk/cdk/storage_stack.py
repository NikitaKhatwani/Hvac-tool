"""Storage infrastructure stack - EFS file system and ECR repositories."""

from typing import Any

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecr as ecr
from aws_cdk import aws_efs as efs
from constructs import Construct


class StorageStack(Stack):
    """
    Creates shared storage for artifacts and container images.

    Components:
    - EFS: Shared file system for simulation artifacts and weather files
    - ECR: Container repositories for API, Worker, UI images
    """

    def __init__(
        self: "StorageStack",
        scope: Construct,
        construct_id: str,
        vpc: ec2.Vpc,
        project_name: str,
        environment_name: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Security group for EFS
        efs_security_group = ec2.SecurityGroup(
            self,
            "EFSSecurityGroup",
            vpc=vpc,
            description="Security group for EFS file system",
            allow_all_outbound=False,
        )

        # Allow NFS (port 2049) from VPC CIDR for ECS tasks to mount EFS
        efs_security_group.add_ingress_rule(
            ec2.Peer.ipv4(vpc.vpc_cidr_block),
            ec2.Port.tcp(2049),
            "Allow NFS from VPC CIDR",
        )

        # EFS File System for artifacts
        self.file_system = efs.FileSystem(
            self,
            "ArtifactsFileSystem",
            vpc=vpc,
            file_system_name=f"{project_name}-{environment_name}-artifacts",
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_group=efs_security_group,
            # Performance settings
            performance_mode=efs.PerformanceMode.GENERAL_PURPOSE,
            throughput_mode=efs.ThroughputMode.ELASTIC,  # Auto-scales
            # Encryption
            encrypted=True,
            # Lifecycle management - move to IA after 30 days
            lifecycle_policy=efs.LifecyclePolicy.AFTER_30_DAYS,
            out_of_infrequent_access_policy=efs.OutOfInfrequentAccessPolicy.AFTER_1_ACCESS,
            # Removal policy
            removal_policy=RemovalPolicy.RETAIN
            if environment_name == "prod"
            else RemovalPolicy.DESTROY,
            enable_automatic_backups=environment_name == "prod",
        )

        # Access point for artifacts (better security isolation)
        self.artifacts_access_point = efs.AccessPoint(
            self,
            "ArtifactsAccessPoint",
            file_system=self.file_system,
            path="/artifacts",
            create_acl=efs.Acl(
                owner_uid="1000",
                owner_gid="1000",
                permissions="755",
            ),
            posix_user=efs.PosixUser(
                uid="1000",
                gid="1000",
            ),
        )

        # ECR Repositories for container images
        self.ecr_repositories = {}

        # Note: Redis uses public.ecr.aws/docker/library/redis:7-alpine
        # so no private ECR repository needed for Redis
        for service in ["api", "worker", "ui"]:
            repo = ecr.Repository(
                self,
                f"{service.capitalize()}Repository",
                repository_name=f"{project_name}/{service}",
                image_scan_on_push=True,
                # Lifecycle rules to clean up old images
                lifecycle_rules=[
                    ecr.LifecycleRule(
                        description="Remove untagged images after 1 day",
                        max_image_age=Duration.days(1),
                        tag_status=ecr.TagStatus.UNTAGGED,
                        rule_priority=1,
                    ),
                    ecr.LifecycleRule(
                        description="Keep last 10 images",
                        max_image_count=10,
                        rule_priority=2,
                    ),
                ],
                removal_policy=RemovalPolicy.DESTROY,
                empty_on_delete=True,
            )
            self.ecr_repositories[service] = repo

            # Output repository URIs
            CfnOutput(
                self,
                f"{service.capitalize()}RepositoryUri",
                value=repo.repository_uri,
                description=f"ECR repository URI for {service}",
                export_name=f"{project_name}-{environment_name}-{service}-repo-uri",
            )

        # Store security group for cross-stack access
        self.efs_security_group = efs_security_group

        # Outputs
        CfnOutput(
            self,
            "FileSystemId",
            value=self.file_system.file_system_id,
            description="EFS File System ID",
            export_name=f"{project_name}-{environment_name}-efs-id",
        )
        CfnOutput(
            self,
            "AccessPointId",
            value=self.artifacts_access_point.access_point_id,
            description="EFS Access Point ID for artifacts",
            export_name=f"{project_name}-{environment_name}-efs-ap-id",
        )
