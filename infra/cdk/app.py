#!/usr/bin/env python3
"""
Cheap Demo Infrastructure - Single EC2 instance deployment.

This CDK app deploys a minimal, cost-effective infrastructure for client demos:
- Single EC2 Spot instance running Docker Compose
- All services (API, Worker, UI, Redis, PostgreSQL) on one machine
- Direct public IP access

Estimated cost: ~$10-15/month

Usage:
    cdk deploy
    cdk deploy --context environment=demo
"""

import os

import aws_cdk as cdk
from cdk.cheap_stack import CheapDemoStack

app = cdk.App()

# Environment configuration
env = cdk.Environment(
    account=os.getenv("CDK_DEFAULT_ACCOUNT"),
    region=os.getenv("CDK_DEFAULT_REGION", "us-east-1"),
)

# Context parameters
environment_name = app.node.try_get_context("environment") or "demo"
project_name = "quest"

# Single stack deployment
stack = CheapDemoStack(
    app,
    f"{project_name}-{environment_name}",
    project_name=project_name,
    environment_name=environment_name,
    env=env,
)

# Add tags
cdk.Tags.of(stack).add("Project", project_name)
cdk.Tags.of(stack).add("Environment", environment_name)
cdk.Tags.of(stack).add("ManagedBy", "CDK")
cdk.Tags.of(stack).add("CostCenter", "demo")

app.synth()
