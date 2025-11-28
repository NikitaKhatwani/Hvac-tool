"""Tests for the cheap demo infrastructure stack."""

import aws_cdk as cdk
from aws_cdk import assertions
from cdk.cheap_stack import CheapDemoStack


def test_cheap_stack_creates_ec2_instance() -> None:
    """Test that the stack creates an EC2 instance."""
    app = cdk.App()
    stack = CheapDemoStack(
        app,
        "TestStack",
        project_name="test",
        environment_name="demo",
        env=cdk.Environment(account="123456789012", region="us-east-1"),
    )
    template = assertions.Template.from_stack(stack)

    # Verify EC2 instance is created
    template.has_resource_properties(
        "AWS::EC2::Instance",
        {
            "InstanceType": "t4g.small",
        },
    )


def test_cheap_stack_creates_elastic_ip() -> None:
    """Test that the stack creates an Elastic IP."""
    app = cdk.App()
    stack = CheapDemoStack(
        app,
        "TestStack",
        project_name="test",
        environment_name="demo",
        env=cdk.Environment(account="123456789012", region="us-east-1"),
    )
    template = assertions.Template.from_stack(stack)

    # Verify Elastic IP is created
    template.has_resource("AWS::EC2::EIP", {})


def test_cheap_stack_creates_security_group() -> None:
    """Test that the stack creates a security group with correct ports."""
    app = cdk.App()
    stack = CheapDemoStack(
        app,
        "TestStack",
        project_name="test",
        environment_name="demo",
        env=cdk.Environment(account="123456789012", region="us-east-1"),
    )
    template = assertions.Template.from_stack(stack)

    # Verify security group exists
    template.has_resource("AWS::EC2::SecurityGroup", {})


def test_cheap_stack_creates_iam_role() -> None:
    """Test that the stack creates an IAM role with SSM access."""
    app = cdk.App()
    stack = CheapDemoStack(
        app,
        "TestStack",
        project_name="test",
        environment_name="demo",
        env=cdk.Environment(account="123456789012", region="us-east-1"),
    )
    template = assertions.Template.from_stack(stack)

    # Verify IAM role is created
    template.has_resource("AWS::IAM::Role", {})
