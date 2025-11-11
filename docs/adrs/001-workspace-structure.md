# ADR-001: uv Workspace Monorepo Structure

## Status

Accepted

## Context

We needed to organize a multi-service Python platform with:
- Multiple independently deployable services (API, Worker, UI, Simulator)
- Shared domain logic and models
- Type safety and consistent tooling across services
- Support for independent service development and testing

## Decision

Adopt **uv workspace monorepo** structure with:

1. **Workspace Layout**:
   - `apps/` - Deployable services (api, worker, simulator, ui)
   - `libs/` - Shared libraries (core)
   - Root `pyproject.toml` defines workspace members

2. **Dependency Management**:
   - Each service has its own `pyproject.toml`
   - Shared `core` library as internal dependency
   - Centralized `uv.lock` for reproducible builds

3. **Tool Configuration**:
   - Centralized ruff, pyright, pytest config in root
   - Consistent code style across all packages

## Consequences

### Positive

- **Independent Deployment**: Each service can be built/deployed separately
- **Code Sharing**: Shared logic in `core` library prevents duplication
- **Type Safety**: pyright validates imports across workspace boundaries
- **Fast Installs**: uv provides fast, reproducible dependency resolution
- **Single Source of Truth**: One lockfile for entire workspace

### Negative

- **Initial Complexity**: More setup than single-service repo
- **Learning Curve**: Team needs to understand workspace concepts
- **Build Time**: Full workspace sync takes longer than single package

## Alternatives Considered

1. **Separate Repositories**:
   - Rejected: Too much overhead for tightly coupled services
   - Would require private package registry for `core` library

2. **Single Package**:
   - Rejected: Poor separation of concerns
   - Cannot deploy services independently

3. **Poetry Workspaces**:
   - Rejected: Less mature, slower than uv
   - uv has better lock file performance

## References

- [uv Documentation](https://github.com/astral-sh/uv)
- [Python Monorepo Best Practices](https://packaging.python.org/guides/single-sourcing-package-version/)
