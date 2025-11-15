"""Tests for ComputeStack platform configuration."""

import aws_cdk as cdk
import aws_cdk.assertions as assertions
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecr as ecr
from aws_cdk import aws_efs as efs
from aws_cdk import aws_rds as rds
from cdk.compute_stack import ComputeStack


def test_default_platform_is_arm64() -> None:
    """Test that default platform is ARM64 when no context is provided."""
    app = cdk.App()

    # Create minimal required stacks/resources
    vpc = ec2.Vpc(app, "TestVpc", max_azs=2)
    database = rds.DatabaseInstance(
        app,
        "TestDB",
        engine=rds.DatabaseInstanceEngine.postgres(version=rds.PostgresEngineVersion.VER_16_1),
        vpc=vpc,
        instance_type=ec2.InstanceType.of(ec2.InstanceClass.BURSTABLE3, ec2.InstanceSize.MICRO),
    )
    file_system = efs.FileSystem(app, "TestEFS", vpc=vpc)
    access_point = efs.AccessPoint(
        app, "TestAccessPoint", file_system=file_system, path="/artifacts"
    )
    ecr_repos = {
        "api": ecr.Repository(app, "APIRepo"),
        "worker": ecr.Repository(app, "WorkerRepo"),
        "ui": ecr.Repository(app, "UIRepo"),
        "redis": ecr.Repository(app, "RedisRepo"),
    }

    # Create compute stack without platform context
    stack = ComputeStack(
        app,
        "TestComputeStack",
        vpc=vpc,
        database=database,
        file_system=file_system,
        artifacts_access_point=access_point,
        ecr_repositories=ecr_repos,
        project_name="test",
        environment_name="dev",
    )

    # Verify that ARM64 is used by default
    template = assertions.Template.from_stack(stack)

    # Check that task definitions use ARM64 architecture
    template.has_resource_properties(
        "AWS::ECS::TaskDefinition",
        {
            "RuntimePlatform": {
                "CpuArchitecture": "ARM64",
                "OperatingSystemFamily": "LINUX",
            }
        },
    )


def test_amd64_platform_configuration() -> None:
    """Test that AMD64 platform can be configured via context."""
    app = cdk.App(context={"platform": "amd64"})

    # Create minimal required stacks/resources
    vpc = ec2.Vpc(app, "TestVpc", max_azs=2)
    database = rds.DatabaseInstance(
        app,
        "TestDB",
        engine=rds.DatabaseInstanceEngine.postgres(version=rds.PostgresEngineVersion.VER_16_1),
        vpc=vpc,
        instance_type=ec2.InstanceType.of(ec2.InstanceClass.BURSTABLE3, ec2.InstanceSize.MICRO),
    )
    file_system = efs.FileSystem(app, "TestEFS", vpc=vpc)
    access_point = efs.AccessPoint(
        app, "TestAccessPoint", file_system=file_system, path="/artifacts"
    )
    ecr_repos = {
        "api": ecr.Repository(app, "APIRepo"),
        "worker": ecr.Repository(app, "WorkerRepo"),
        "ui": ecr.Repository(app, "UIRepo"),
        "redis": ecr.Repository(app, "RedisRepo"),
    }

    # Create compute stack with AMD64 platform context
    stack = ComputeStack(
        app,
        "TestComputeStack",
        vpc=vpc,
        database=database,
        file_system=file_system,
        artifacts_access_point=access_point,
        ecr_repositories=ecr_repos,
        project_name="test",
        environment_name="dev",
    )

    # Verify that X86_64 is used
    template = assertions.Template.from_stack(stack)

    # Check that task definitions use X86_64 architecture
    template.has_resource_properties(
        "AWS::ECS::TaskDefinition",
        {
            "RuntimePlatform": {
                "CpuArchitecture": "X86_64",
                "OperatingSystemFamily": "LINUX",
            }
        },
    )


def test_arm64_platform_explicit_configuration() -> None:
    """Test that ARM64 platform can be explicitly configured via context."""
    app = cdk.App(context={"platform": "arm64"})

    # Create minimal required stacks/resources
    vpc = ec2.Vpc(app, "TestVpc", max_azs=2)
    database = rds.DatabaseInstance(
        app,
        "TestDB",
        engine=rds.DatabaseInstanceEngine.postgres(version=rds.PostgresEngineVersion.VER_16_1),
        vpc=vpc,
        instance_type=ec2.InstanceType.of(ec2.InstanceClass.BURSTABLE3, ec2.InstanceSize.MICRO),
    )
    file_system = efs.FileSystem(app, "TestEFS", vpc=vpc)
    access_point = efs.AccessPoint(
        app, "TestAccessPoint", file_system=file_system, path="/artifacts"
    )
    ecr_repos = {
        "api": ecr.Repository(app, "APIRepo"),
        "worker": ecr.Repository(app, "WorkerRepo"),
        "ui": ecr.Repository(app, "UIRepo"),
        "redis": ecr.Repository(app, "RedisRepo"),
    }

    # Create compute stack with ARM64 platform context
    stack = ComputeStack(
        app,
        "TestComputeStack",
        vpc=vpc,
        database=database,
        file_system=file_system,
        artifacts_access_point=access_point,
        ecr_repositories=ecr_repos,
        project_name="test",
        environment_name="dev",
    )

    # Verify that ARM64 is used
    template = assertions.Template.from_stack(stack)

    # Check that task definitions use ARM64 architecture
    template.has_resource_properties(
        "AWS::ECS::TaskDefinition",
        {
            "RuntimePlatform": {
                "CpuArchitecture": "ARM64",
                "OperatingSystemFamily": "LINUX",
            }
        },
    )
