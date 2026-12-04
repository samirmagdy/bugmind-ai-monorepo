from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional, cast

from app.api import deps
from app.core.config import settings
from app.models.user import User
from app.models.job import Job
from app.schemas.job import JobResponse, EpicJobCreateRequest
from app.services.jobs.worker import create_job
from app.services.jobs.queue import enqueue_job
from app.services.subscription.limit_checker import LimitChecker
from app.core.rbac import Action, require_workspace_permission

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _job_payload(request: EpicJobCreateRequest) -> dict:
    return request.model_dump(exclude_none=True)


def _get_owned_job(db: Session, current_user: User, job_id: str) -> Job:
    job = db.query(Job).filter(
        Job.id == job_id,
        Job.user_id == cast(int, current_user.id)
    ).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


def _enqueue_durable(job: Job, payload: dict) -> None:
    """Production always requires Redis queue. Dev may still fail closed for clarity."""
    if enqueue_job(job, payload):
        return

    detail = {
        "code": "QUEUE_UNAVAILABLE",
        "message": "Background job queue is unavailable. The durable worker path is required.",
        "user_action": "Retry shortly or contact support if Redis/worker is down.",
    }
    if settings.is_production:
        raise HTTPException(status_code=503, detail=detail)

    # Development: still fail closed so local setups notice missing Redis/worker
    # instead of silently running work inside the API process.
    raise HTTPException(status_code=503, detail=detail)


def _job_workspace_id(db: Session, current_user: User) -> int:
    workspace_id = require_workspace_permission(db, current_user, Action.AI_GENERATE)
    return cast(int, workspace_id)


def _clone_job_for_restart(
    db: Session,
    source_job: Job,
    *,
    retry_of_job_id: str | None = None,
    resume_of_job_id: str | None = None,
) -> Job:
    if not source_job.request_payload:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "JOB_PAYLOAD_MISSING",
                "message": "This job was created before retry data was stored.",
                "user_action": "Start the workflow again from the main screen.",
            },
        )

    return create_job(
        db=db,
        user_id=cast(int, source_job.user_id),
        job_type=cast(str, source_job.job_type),
        target_key=cast(str, source_job.target_key),
        project_key=cast(str, source_job.project_key),
        workspace_id=cast(Optional[int], source_job.workspace_id),
        request_payload=cast(Optional[dict], source_job.request_payload),
        retry_of_job_id=retry_of_job_id,
        resume_of_job_id=resume_of_job_id,
        retry_count=(cast(int, source_job.retry_count) or 0) + 1,
    )

@router.post("/epic-test-generation", response_model=JobResponse)
def create_epic_test_generation_job(
    request: EpicJobCreateRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user)
):
    workspace_id = _job_workspace_id(db, current_user)
    LimitChecker.check_and_increment(db, cast(int, current_user.id), "/jobs/epic-test-generation", 0)
    job = create_job(
        db=db,
        user_id=cast(int, current_user.id),
        job_type="epic_test_generation",
        target_key=request.epic_key,
        project_key=request.project_key or request.epic_key.split("-", 1)[0],
        workspace_id=workspace_id,
        request_payload=_job_payload(request),
    )
    _enqueue_durable(job, _job_payload(request))
    return job

@router.post("/epic-audit", response_model=JobResponse)
def create_epic_audit_job(
    request: EpicJobCreateRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user)
):
    workspace_id = _job_workspace_id(db, current_user)
    LimitChecker.check_and_increment(db, cast(int, current_user.id), "/jobs/epic-audit", 0)
    job = create_job(
        db,
        cast(int, current_user.id),
        "epic_audit",
        request.epic_key,
        request.project_key or request.epic_key.split("-", 1)[0],
        workspace_id=workspace_id,
        request_payload=_job_payload(request),
    )
    _enqueue_durable(job, _job_payload(request))
    return job

@router.post("/brd-coverage-comparison", response_model=JobResponse)
def create_brd_coverage_job(
    request: EpicJobCreateRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user)
):
    workspace_id = _job_workspace_id(db, current_user)
    LimitChecker.check_and_increment(db, cast(int, current_user.id), "/jobs/brd-coverage", 0)
    if not request.brd_text or not request.brd_text.strip():
        raise HTTPException(
            status_code=400,
            detail={
                "code": "BRD_TEXT_REQUIRED",
                "message": "BRD text is required to start an async coverage comparison.",
                "user_action": "Load a BRD attachment or paste BRD text before starting the job.",
            },
        )

    job = create_job(
        db,
        cast(int, current_user.id),
        "brd_coverage",
        request.epic_key,
        request.project_key or request.epic_key.split("-", 1)[0],
        workspace_id=workspace_id,
        request_payload=_job_payload(request),
    )
    _enqueue_durable(job, _job_payload(request))
    return job

@router.get("", response_model=List[JobResponse])
def get_jobs(
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user)
):
    jobs = db.query(Job).filter(
        Job.user_id == cast(int, current_user.id)
    ).order_by(Job.created_at.desc()).offset(skip).limit(max(1, min(limit, 200))).all()
    return jobs


@router.post("/{job_id}/retry", response_model=JobResponse)
def retry_job(
    job_id: str,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    source_job = _get_owned_job(db, current_user, job_id)
    if source_job.status not in ["failed", "cancelled"]:
        raise HTTPException(status_code=400, detail="Only failed or cancelled jobs can be retried.")

    job = _clone_job_for_restart(db, source_job, retry_of_job_id=cast(str, source_job.id))
    _enqueue_durable(job, cast(dict, job.request_payload or {}))
    return job


@router.post("/{job_id}/resume", response_model=JobResponse)
def resume_job(
    job_id: str,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    source_job = _get_owned_job(db, current_user, job_id)
    if source_job.status not in ["partial_result_ready", "failed", "cancelled"]:
        raise HTTPException(status_code=400, detail="Only interrupted jobs can be resumed.")

    job = _clone_job_for_restart(db, source_job, resume_of_job_id=cast(str, source_job.id))
    payload = dict(cast(dict, job.request_payload or {}))
    if source_job.result_payload:
        payload["resume_source_job_id"] = cast(str, source_job.id)
        payload["resume_source_payload"] = cast(dict, source_job.result_payload)
        job.request_payload = payload
        db.add(job)
        db.commit()
        db.refresh(job)
    _enqueue_durable(job, payload)
    return job

@router.get("/{job_id}", response_model=JobResponse)
def get_job(job_id: str, db: Session = Depends(deps.get_db), current_user: User = Depends(deps.get_current_user)):
    return _get_owned_job(db, current_user, job_id)

@router.post("/{job_id}/cancel", response_model=JobResponse)
def cancel_job(job_id: str, db: Session = Depends(deps.get_db), current_user: User = Depends(deps.get_current_user)):
    job = _get_owned_job(db, current_user, job_id)
    
    if job.status in ["completed", "failed", "cancelled"]:
        raise HTTPException(status_code=400, detail="Cannot cancel a job that is already finished.")
        
    job.is_cancelled = True
    job.status = "cancelled"
    db.commit()
    db.refresh(job)
    return job
