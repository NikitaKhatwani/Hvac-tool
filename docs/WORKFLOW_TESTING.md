# CI/CD Workflow Testing with Act

This document explains how to test GitHub Actions workflows locally using [act](https://github.com/nektos/act).

## Prerequisites

Install act:
```bash
# macOS
brew install act

# Linux
curl -s https://raw.githubusercontent.com/nektos/act/master/install.sh | sudo bash

# Windows
choco install act-cli
```

## Configuration Files

The repository provides example configuration files that you'll need to set up locally:

### `.actrc` (user-specific, gitignored)

Create your local `.actrc` file from the example:

```bash
cp .actrc.example .actrc
```

Then customize for your environment:
- Uses `catthehacker/ubuntu:act-latest` image (larger, includes more tools)
- References `.secrets` file for mock secrets
- Enables offline mode for cached actions
- **For M-series Macs**: Uncomment the `--container-architecture linux/amd64` line

**Note**: This file is gitignored because it contains user-specific configuration (like architecture settings).

### `.secrets` (user-specific, gitignored)
Contains mock secrets for testing workflows locally. **This file is gitignored** to prevent accidental commit of real secrets.

Mock secrets included:
- `GITHUB_TOKEN` - GitHub authentication
- `AWS_GITHUB_OIDC_ROLE_ARN` - AWS IAM role for deployments
- `AWS_REGION` - AWS region
- `CODECOV_TOKEN` - Code coverage reporting
- `CLAUDE_CODE_OAUTH_TOKEN` - Claude Code integration

**Note**: These are mock values for local testing only and will not work with real services.

## Testing Workflows

### List Available Workflows

```bash
act -l
```

This shows all jobs, their workflow files, and triggering events.

### Test Specific Jobs

#### Lint Job
```bash
act push -j lint
```

#### Type Check Job
```bash
act push -j type-check
```

#### Test Job (without EnergyPlus)
```bash
act push -j test --matrix energyplus:without
```

#### Test Job (with EnergyPlus)
```bash
act push -j test --matrix energyplus:with
```

#### Docker Build Jobs
```bash
act push -j docker-build --matrix service:api
act push -j docker-build --matrix service:worker
act push -j docker-build --matrix service:ui
```

### Test All CI Jobs
```bash
act push
```

This will run all jobs that trigger on `push` events.

### Test Pull Request Workflows
```bash
act pull_request
```

### Dry Run Mode

Use `-n` or `--dryrun` to see what would be executed without actually running:
```bash
act push -j lint -n
```

## Workflow Files

The repository contains the following workflows:

### `ci.yml` (Main CI Pipeline)
**Trigger**: push to main/feature/**, pull requests to main

**Jobs**:
1. **lint** - Runs ruff linter
2. **type-check** - Runs pyright type checker
3. **test** - Runs pytest with coverage (matrix: with/without EnergyPlus)
4. **docker-build** - Builds Docker images (matrix: api, worker, ui)
5. **status** - Reports overall CI status

### `deploy.yml` (Deployment)
**Trigger**: Manual (`workflow_dispatch`)

**Inputs**:
- `environment`: dev or prod
- `deploy_target`: docker, cdk, or both

**Jobs**:
1. **ensure-ecr-repos** - Creates ECR repositories
2. **build-and-push** - Builds and pushes Docker images to ECR
3. **deploy-cdk** - Deploys CDK infrastructure
4. **deploy-success** - Reports deployment status

### `claude.yml` (Claude Code Integration)
**Trigger**: Issue/PR comments containing `@claude`, new issues with `@claude`

**Jobs**:
1. **claude** - Runs Claude Code action to respond to mentions

### `claude-code-review.yml` (Automated PR Reviews)
**Trigger**: Pull request opened or synchronized

**Jobs**:
1. **claude-review** - Claude Code reviews PR and posts feedback

## Common Issues and Solutions

### Issue: "File is not defined" error with setup-uv@v7

**Solution**: This is a known issue with act using Node 18. If you created your `.actrc` from `.actrc.example`, it configures `--action-offline-mode` to use cached actions, which resolves this.

If you still encounter issues, you can:
1. Clear act cache: `rm -rf ~/.cache/act`
2. Re-run the workflow to re-download actions

### Issue: Authentication errors when cloning actions

**Solution**: Use `--action-offline-mode` (configured in `.actrc.example`) to use cached actions instead of re-downloading. This should already be enabled if you copied from the example file.

### Issue: Missing dependencies in type-check/lint jobs

**Fixed**: CI workflow now uses `uv sync --frozen --all-packages` for all jobs that require the full workspace.

### Issue: Docker builds fail on M-series Macs

**Solution**: Edit your local `.actrc` file and uncomment the line:
```bash
--container-architecture linux/amd64
```

This forces x86_64 emulation on ARM Macs. Alternatively, pass this flag on the command line:
```bash
act push -j lint --container-architecture linux/amd64
```

### Issue: Codecov upload fails

**Expected**: When testing locally, Codecov uploads will fail because the mock token isn't valid. This is normal and doesn't indicate a workflow problem. The workflow step is configured with `fail_ci_if_error: false` so it won't fail the job.

### Issue: AWS credentials errors in deploy workflow

**Expected**: The deploy workflow requires real AWS credentials with OIDC setup. Local testing will fail authentication, but you can use `-n` dry run mode to validate the workflow structure.

## Debugging Tips

### View detailed logs
```bash
act push -j lint --verbose
```

### Use specific container image
```bash
act push -j lint -P ubuntu-latest=catthehacker/ubuntu:full-latest
```

### Set environment variables
```bash
act push -j lint --env DEBUG=true
```

### Override secrets
```bash
act push -j lint -s GITHUB_TOKEN=my_custom_token
```

### Bind mount specific directory
```bash
act push -j lint --bind
```

## Performance Optimization

### Cache Docker images
Act caches the container images, so subsequent runs are much faster. First run will download ~2GB of images.

### Use smaller images for faster startup
For simple jobs, you can use a smaller image:
```bash
act push -j lint -P ubuntu-latest=catthehacker/ubuntu:act-22.04
```

### Run specific jobs only
Instead of running all jobs, target specific ones:
```bash
act push -j lint -j type-check
```

## Integration with Development Workflow

### Pre-push Hook
Add to `.git/hooks/pre-push`:
```bash
#!/bin/bash
echo "Running CI checks locally..."
act push -j lint -j type-check
```

### Make target
Add to `Makefile`:
```make
.PHONY: test-ci
test-ci:
	@echo "Testing CI workflows locally..."
	@act push -j lint -j type-check

.PHONY: test-ci-all
test-ci-all:
	@echo "Testing all CI workflows locally..."
	@act push
```

Then run:
```bash
make test-ci        # Run lint and type-check
make test-ci-all    # Run all CI jobs
```

## Known Limitations

1. **OIDC/AWS Authentication**: act doesn't support GitHub OIDC tokens, so AWS deployment workflows can only be dry-run tested locally.

2. **Secrets**: act uses mock secrets, so any workflow that requires real API authentication will fail (but the workflow structure can still be validated).

3. **GitHub API**: Some actions that interact with the GitHub API (creating comments, updating PRs) will fail locally.

4. **Matrix Limitations**: When testing matrix builds, you must specify which matrix variant to run using `--matrix key:value`.

5. **Composite Actions**: Some complex composite actions may behave differently in act vs GitHub Actions.

## Fixes Applied

### CI Workflow (`ci.yml`)

**Issue**: Type checking and linting jobs failed because dependencies weren't fully installed in the monorepo workspace.

**Fix**: Changed dependency installation from:
```yaml
run: uv sync --frozen
```

To:
```yaml
run: uv sync --frozen --all-packages
```

This ensures all workspace packages (apps/*, libs/*) are installed, not just the root package.

**Affected Jobs**:
- `lint` (line 34)
- `type-check` (line 56)

The `test` job already had this flag, which is why it was working correctly.

## Further Reading

- [act GitHub Repository](https://github.com/nektos/act)
- [act Usage Documentation](https://nektosact.com/usage/index.html)
- [GitHub Actions Documentation](https://docs.github.com/en/actions)
