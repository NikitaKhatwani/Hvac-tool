"""Artifact download endpoints."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse
from sqlmodel import col, select

from app.auth import user_has_run_access
from app.deps import AppSettings, CurrentUser, DBSession
from core.config import get_settings
from core.dto import ArtifactResponse
from core.models import Artifact, Run

router = APIRouter()


def _ensure_artifact_access(
    db: DBSession,
    artifact: Artifact,
    user: CurrentUser,
    settings: AppSettings,
) -> None:
    """Ensure the current user may access the artifact."""
    run = db.get(Run, artifact.run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found for artifact",
        )

    if not user_has_run_access(user, run, settings=settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this artifact",
        )


@router.get("", response_model=list[ArtifactResponse])
async def list_artifacts(
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
    run_id: str | None = None,
    kind: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[Artifact]:
    """List simulation artifacts with filters."""
    query = select(Artifact)
    run_uuid: UUID | None = None

    if run_id:
        try:
            run_uuid = UUID(run_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid run ID",
            ) from exc
        query = query.where(Artifact.run_id == run_uuid)
    if kind:
        query = query.where(Artifact.kind == kind)

    if settings.auth_enabled and user and not user.is_admin():
        if run_id and run_uuid is not None:
            run = db.get(Run, run_uuid)
            if not run:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
            if not user_has_run_access(user, run, settings=settings):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Not authorized to access artifacts for this run",
                )
        else:
            tenant_scope = user.tenant_scope
            query = query.join(Run, col(Run.id) == col(Artifact.run_id))
            if tenant_scope:
                query = query.where(Run.tenant == tenant_scope)
            else:
                query = query.where(Run.user == user.user_id)

    query = query.offset(skip).limit(limit).order_by(col(Artifact.created_at).desc())

    artifacts = db.exec(query).all()
    return list(artifacts)


@router.get("/{artifact_id}/download")
async def download_artifact(
    artifact_id: int,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
) -> FileResponse:
    """Download artifact file by ID."""
    artifact = db.get(Artifact, artifact_id)
    if not artifact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")

    _ensure_artifact_access(db, artifact, user, settings)

    file_path = get_settings().artifacts_base_path / artifact.path
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Artifact file not found on disk",
        )

    return FileResponse(
        path=str(file_path),
        filename=artifact.filename,
        media_type="application/octet-stream",
    )


@router.get("/{artifact_id}/idf")
async def download_idf(
    artifact_id: int,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
) -> FileResponse:
    """Download IDF file (convenience endpoint)."""
    artifact = db.get(Artifact, artifact_id)
    if not artifact or artifact.kind != "idf":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="IDF artifact not found",
        )

    _ensure_artifact_access(db, artifact, user, settings)

    file_path = get_settings().artifacts_base_path / artifact.path
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="IDF file not found on disk",
        )

    return FileResponse(
        path=str(file_path),
        filename=artifact.filename,
        media_type="text/plain",
    )
