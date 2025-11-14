"""Database infrastructure stack - RDS PostgreSQL."""

from typing import TYPE_CHECKING, Any, cast

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct

if TYPE_CHECKING:
    from aws_cdk.aws_secretsmanager import ISecret


class DatabaseStack(Stack):
    """
    Creates RDS PostgreSQL database with Multi-AZ for production.

    Features:
    - PostgreSQL 16
    - Multi-AZ deployment for high availability
    - Automated backups (7 days retention)
    - Encryption at rest and in transit
    - Credentials stored in Secrets Manager
    - Auto minor version upgrades
    """

    def __init__(
        self: "DatabaseStack",
        scope: Construct,
        construct_id: str,
        vpc: ec2.Vpc,
        project_name: str,
        environment_name: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Database Security Group
        db_security_group = ec2.SecurityGroup(
            self,
            "DatabaseSecurityGroup",
            vpc=vpc,
            description="Security group for PostgreSQL instance",
            allow_all_outbound=False,
        )
        self.database_security_group = db_security_group
        db_security_group.add_ingress_rule(
            ec2.Peer.ipv4(vpc.vpc_cidr_block),
            ec2.Port.tcp(5432),
            "Allow PostgreSQL from within VPC",
        )

        # Database credentials secret
        self.db_secret = secretsmanager.Secret(
            self,
            "DBSecret",
            secret_name=f"{project_name}/{environment_name}/database",
            description=f"Database credentials for {project_name} {environment_name}",
            generate_secret_string=secretsmanager.SecretStringGenerator(
                secret_string_template='{"username": "postgres"}',  # noqa: S106
                generate_string_key="password",
                exclude_characters='"@/\\',
                password_length=32,
            ),
        )

        # RDS PostgreSQL instance
        self.database = rds.DatabaseInstance(
            self,
            "Database",
            database_name="energyplus",
            engine=rds.DatabaseInstanceEngine.postgres(version=rds.PostgresEngineVersion.VER_16),
            # Instance sizing based on environment (cost-optimized)
            # Dev: t4g.micro (~$12/month) - sufficient for development/testing
            # Prod: t4g.medium (~$50/month) - better performance for production
            instance_type=ec2.InstanceType.of(
                ec2.InstanceClass.BURSTABLE4_GRAVITON,
                ec2.InstanceSize.MEDIUM if environment_name == "prod" else ec2.InstanceSize.MICRO,
            ),
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            # Multi-AZ for production, single-AZ for dev
            multi_az=environment_name == "prod",
            # Storage configuration (cost-optimized)
            # Dev: 20GB (~$2.3/month) - sufficient for development
            # Prod: 100GB (~$11.5/month) with auto-scaling to 500GB
            allocated_storage=100 if environment_name == "prod" else 20,
            max_allocated_storage=500 if environment_name == "prod" else 100,
            storage_type=rds.StorageType.GP3,
            storage_encrypted=True,
            # Credentials from Secrets Manager
            credentials=rds.Credentials.from_secret(cast("ISecret", self.db_secret)),
            # Backup configuration
            backup_retention=Duration.days(7 if environment_name == "prod" else 1),
            preferred_backup_window="03:00-04:00",  # 3-4 AM UTC
            preferred_maintenance_window="sun:04:00-sun:05:00",  # Sunday 4-5 AM UTC
            # Auto minor version upgrades
            auto_minor_version_upgrade=True,
            # Delete protection for production
            deletion_protection=environment_name == "prod",
            removal_policy=RemovalPolicy.SNAPSHOT
            if environment_name == "prod"
            else RemovalPolicy.DESTROY,
            # CloudWatch logs
            cloudwatch_logs_exports=["postgresql"],
            cloudwatch_logs_retention=logs.RetentionDays.ONE_MONTH,
            # Performance Insights
            enable_performance_insights=environment_name == "prod",
            performance_insight_retention=rds.PerformanceInsightRetention.DEFAULT
            if environment_name == "prod"
            else None,
            security_groups=[db_security_group],
        )

        # Outputs
        CfnOutput(
            self,
            "DBEndpoint",
            value=self.database.db_instance_endpoint_address,
            description="Database endpoint address",
            export_name=f"{project_name}-{environment_name}-db-endpoint",
        )
        CfnOutput(
            self,
            "DBPort",
            value=str(self.database.db_instance_endpoint_port),
            description="Database port",
        )
        CfnOutput(
            self,
            "DBSecretArn",
            value=self.db_secret.secret_arn,
            description="ARN of the database credentials secret",
            export_name=f"{project_name}-{environment_name}-db-secret-arn",
        )
        CfnOutput(self, "DBName", value="energyplus", description="Database name")
