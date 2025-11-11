#!/usr/bin/env python3
import os

import aws_cdk as cdk
from cdk.compute_stack import ComputeStack
from cdk.database_stack import DatabaseStack
from cdk.monitoring_stack import MonitoringStack
from cdk.network_stack import NetworkStack
from cdk.storage_stack import StorageStack

app = cdk.App()

# Environment configuration
env = cdk.Environment(
    account=os.getenv("CDK_DEFAULT_ACCOUNT"), region=os.getenv("CDK_DEFAULT_REGION", "us-east-1")
)

# Context parameters (can be overridden via cdk.json or CLI)
environment_name = app.node.try_get_context("environment") or "dev"
project_name = "quest"

# Stack naming convention: {project}-{environment}-{component}
stack_prefix = f"{project_name}-{environment_name}"

# 1. Network Stack - VPC, subnets, security groups
network_stack = NetworkStack(
    app,
    f"{stack_prefix}-network",
    project_name=project_name,
    environment_name=environment_name,
    env=env,
)

# 2. Database Stack - RDS PostgreSQL
database_stack = DatabaseStack(
    app,
    f"{stack_prefix}-database",
    vpc=network_stack.vpc,
    project_name=project_name,
    environment_name=environment_name,
    env=env,
)
database_stack.add_dependency(network_stack)

# 3. Storage Stack - EFS + ECR repositories
storage_stack = StorageStack(
    app,
    f"{stack_prefix}-storage",
    vpc=network_stack.vpc,
    project_name=project_name,
    environment_name=environment_name,
    env=env,
)
storage_stack.add_dependency(network_stack)

# 4. Compute Stack - ECS Fargate, ALB, Redis, services
compute_stack = ComputeStack(
    app,
    f"{stack_prefix}-compute",
    vpc=network_stack.vpc,
    database=database_stack.database,
    file_system=storage_stack.file_system,
    artifacts_access_point=storage_stack.artifacts_access_point,
    ecr_repositories=storage_stack.ecr_repositories,
    project_name=project_name,
    environment_name=environment_name,
    env=env,
)
compute_stack.add_dependency(network_stack)
compute_stack.add_dependency(database_stack)
compute_stack.add_dependency(storage_stack)

# 5. Monitoring Stack - CloudWatch dashboards and alarms
monitoring_stack = MonitoringStack(
    app,
    f"{stack_prefix}-monitoring",
    alb=compute_stack.alb,
    ecs_services=compute_stack.ecs_services,
    database=database_stack.database,
    project_name=project_name,
    environment_name=environment_name,
    env=env,
)
monitoring_stack.add_dependency(compute_stack)

# Add tags to all stacks
for stack in [
    network_stack,
    database_stack,
    storage_stack,
    compute_stack,
    monitoring_stack,
]:
    cdk.Tags.of(stack).add("Project", project_name)
    cdk.Tags.of(stack).add("Environment", environment_name)
    cdk.Tags.of(stack).add("ManagedBy", "CDK")

app.synth()
