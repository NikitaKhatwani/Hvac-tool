# GitHub Actions Workflows

## AWS Authentication Setup

This repository uses GitHub Actions OIDC (OpenID Connect) provider for secure, temporary AWS credentials. This eliminates the need for long-lived AWS access keys.

### Prerequisites

You need to configure an IAM role in your AWS account that trusts the GitHub OIDC provider.

### Step 1: Create the GitHub OIDC Provider in AWS

If you haven't already set up the GitHub OIDC provider in your AWS account, follow these steps:

1. Open the IAM console in AWS
2. Navigate to **Identity providers** → **Add provider**
3. Choose **OpenID Connect**
4. Configure the provider:
   - **Provider URL**: `https://token.actions.githubusercontent.com`
   - **Audience**: `sts.amazonaws.com`
5. Click **Add provider**

### Step 2: Create an IAM Role for GitHub Actions

Create an IAM role with the following trust policy:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::YOUR_ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com"
        },
        "StringLike": {
          "token.actions.githubusercontent.com:sub": "repo:YOUR_ORG/YOUR_REPO:*"
        }
      }
    }
  ]
}
```

**Important**: Replace:
- `YOUR_ACCOUNT_ID` with your AWS account ID
- `YOUR_ORG/YOUR_REPO` with your GitHub organization and repository name (e.g., `samuelduchesne/amazon-cap`)

### Step 3: Attach Policies to the Role

Attach the necessary AWS policies to allow the role to:
- Push/pull from ECR repositories
- Deploy CloudFormation stacks (for CDK)
- Create and manage AWS resources as needed by your infrastructure

Example policies you might need:
- `AmazonEC2ContainerRegistryPowerUser` - For ECR operations
- Custom policy for CDK deployments with CloudFormation permissions
- Additional policies based on your infrastructure requirements

### Step 4: Configure GitHub Secret

Add the IAM role ARN as a GitHub secret:

1. Go to your GitHub repository → **Settings** → **Secrets and variables** → **Actions**
2. Create a new repository secret:
   - **Name**: `AWS_GITHUB_OIDC_ROLE_ARN`
   - **Value**: `arn:aws:iam::YOUR_ACCOUNT_ID:role/YOUR_ROLE_NAME`

### Step 5: Configure AWS Region (Optional)

If you want to deploy to a region other than `us-east-1`, add another secret:

- **Name**: `AWS_REGION`
- **Value**: Your AWS region (e.g., `us-west-2`)

## Deploy Workflow

The `deploy.yml` workflow supports manual deployment with the following options:

- **Environment**: Choose `dev` or `prod`
- **Deploy Target**: Choose `docker` (images only), `cdk` (infrastructure only), or `both`

### Workflow Jobs

1. **ensure-ecr-repos**: Deploys the StorageStack to ensure ECR repositories exist
2. **build-and-push**: Builds and pushes Docker images to ECR
3. **deploy-cdk**: Deploys the full CDK stack
4. **deploy-success**: Reports deployment status and creates a summary

## Security Benefits of OIDC

- ✅ No long-lived credentials stored in GitHub
- ✅ Automatic credential expiry (typically 1 hour)
- ✅ Better audit trail in AWS CloudTrail
- ✅ Follows AWS security best practices
- ✅ Reduced risk if GitHub is compromised

## Troubleshooting

### Error: "Not authorized to perform sts:AssumeRoleWithWebIdentity"

This usually means:
- The IAM role trust policy is incorrect
- The role ARN in the GitHub secret is incorrect
- The GitHub OIDC provider is not configured in your AWS account

### Error: "Access Denied" during deployment

The IAM role needs additional permissions. Review the CloudFormation/CDK operations being performed and add the necessary IAM policies to the role.

## Additional Resources

- [GitHub Actions OIDC Documentation](https://docs.github.com/en/actions/deployment/security-hardening-your-deployments/configuring-openid-connect-in-amazon-web-services)
- [AWS IAM OIDC Identity Providers](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html)
- [aws-actions/configure-aws-credentials](https://github.com/aws-actions/configure-aws-credentials)
