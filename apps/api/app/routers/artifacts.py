"""Artifact download endpoints."""

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse
from sqlmodel import col, select

from app.deps import DBSession
from core.config import get_settings
from core.dto import ArtifactResponse
from core.models import Artifact

router = APIRouter()


@router.get("", response_model=list[ArtifactResponse])
async def list_artifacts(
    db: DBSession,
    run_id: str | None = None,
    kind: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[Artifact]:
    """List simulation artifacts with filters."""
    query = select(Artifact)

    if run_id:
        query = query.where(Artifact.run_id == run_id)
    if kind:
        query = query.where(Artifact.kind == kind)

    query = query.offset(skip).limit(limit).order_by(col(Artifact.created_at).desc())

    artifacts = db.exec(query).all()
    return list(artifacts)


@router.get("/{artifact_id}/download")
async def download_artifact(artifact_id: int, db: DBSession) -> FileResponse:
    """Download artifact file by ID."""
    artifact = db.get(Artifact, artifact_id)
    if not artifact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")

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
async def download_idf(artifact_id: int, db: DBSession) -> FileResponse:
    """Download IDF file (convenience endpoint)."""
    artifact = db.get(Artifact, artifact_id)
    if not artifact or artifact.kind != "idf":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="IDF artifact not found",
        )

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
