import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api import deps
from app.core.audit import log_audit
from app.core.rate_limit import rate_limiter
from app.models.user import User
from app.schemas.bug import (
    BulkAnalyzeRequest,
    BulkBrdCompareRequest,
    BulkTestGenerationRequest,
    BulkTestGenerationResponse,
    FindingGenerationRequest,
    GapAnalysisResponse,
    ManualBugGenerationResponse,
    PreviewPreparationRequest,
    PreviewPreparationResponse,
    QualityCheckRequest,
    StoryAnalysisRequest,
    SubmitBugsRequest,
    SubmitBugsResponse,
    TestCaseGenerationRequest,
    TestSuiteResponse,
)
from app.services.ai.workflows import (
    bulk_analyze_stories_response,
    bulk_compare_brd_response,
    generate_bulk_test_suites_response,
    generate_findings_response,
    generate_test_suite_response,
    get_usage_summary,
    prepare_bug_preview_response,
    submit_bugs_response,
)
from app.services.ai.audit_metadata import build_ai_generation_audit_metadata
from app.services.subscription.limit_checker import LimitChecker
from app.services.ai.quality_scorer import score_bug_input
from app.services.ai.story_analyzer import analyze_story_context
from app.core.rbac import Action, require_workspace_permission


router = APIRouter()


def _audit_ai_generation(
    *,
    action: str,
    request: Request,
    req: Any,
    db: Session,
    current_user: User,
    generation_source: str,
    start_time: float,
    success: bool,
    response_payload: Any = None,
    failure_reason: str | None = None,
    output_count: int | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    duration_ms = int((time.monotonic() - start_time) * 1000)
    metadata = build_ai_generation_audit_metadata(
        request_payload=req,
        response_payload=response_payload,
        current_user=current_user,
        generation_source=generation_source,
        request_path=str(request.url.path),
        duration_ms=duration_ms,
        success=success,
        failure_reason=failure_reason,
        output_count=output_count,
        extra=extra,
    )
    log_audit(
        action,
        current_user.id,
        workspace_id=current_user.default_workspace_id,
        db=db,
        **metadata,
    )


def _require_ai_generation(db: Session, current_user: User, endpoint: str) -> None:
    require_workspace_permission(db, current_user, Action.AI_GENERATE)
    LimitChecker.check_and_increment(db, current_user.id, endpoint, 0)


@router.get("/usage")
def get_usage(
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    return get_usage_summary(db, current_user)


@router.post("/generate", response_model=GapAnalysisResponse)
async def generate_bug_report(
    request: Request,
    req: FindingGenerationRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    rate_limiter.check("ai.generate", str(current_user.id), limit=10, window_seconds=60)
    _require_ai_generation(db, current_user, "/generate")
    start_time = time.monotonic()
    try:
        response = await generate_findings_response(req, db, current_user, include_analysis_summary=True)
        _audit_ai_generation(
            action="ai.generate",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="gap_analysis",
            start_time=start_time,
            success=True,
            response_payload=response,
            output_count=len(response.bugs),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "generation_type": "gap_analysis",
            },
        )
        return response
    except Exception as exc:
        _audit_ai_generation(
            action="ai.generate",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="gap_analysis",
            start_time=start_time,
            success=False,
            failure_reason=str(getattr(exc, "detail", None) or exc),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "generation_type": "gap_analysis",
            },
        )
        raise


@router.post("/generate/manual", response_model=ManualBugGenerationResponse)
async def generate_manual_bug_report(
    request: Request,
    req: FindingGenerationRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    rate_limiter.check("ai.generate", str(current_user.id), limit=10, window_seconds=60)
    _require_ai_generation(db, current_user, "/generate/manual")
    start_time = time.monotonic()
    try:
        response = await generate_findings_response(req, db, current_user, include_analysis_summary=False)
        _audit_ai_generation(
            action="ai.generate.manual",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="manual_bug",
            start_time=start_time,
            success=True,
            response_payload=response,
            output_count=len(response.bugs),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "generation_type": "manual",
            },
        )
        return response
    except Exception as exc:
        _audit_ai_generation(
            action="ai.generate.manual",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="manual_bug",
            start_time=start_time,
            success=False,
            failure_reason=str(getattr(exc, "detail", None) or exc),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "generation_type": "manual",
            },
        )
        raise


@router.post("/test-cases", response_model=TestSuiteResponse)
async def generate_test_suite(
    request: Request,
    req: TestCaseGenerationRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    rate_limiter.check("ai.test_cases", str(current_user.id), limit=5, window_seconds=60)
    _require_ai_generation(db, current_user, "/test-cases")
    start_time = time.monotonic()
    try:
        response = await generate_test_suite_response(req, db, current_user)
        _audit_ai_generation(
            action="ai.test_cases",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="test_cases",
            start_time=start_time,
            success=True,
            response_payload=response,
            output_count=len(response.test_cases),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "generation_type": "test_cases",
                "selected_categories": req.test_categories,
            },
        )
        return response
    except Exception as exc:
        _audit_ai_generation(
            action="ai.test_cases",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="test_cases",
            start_time=start_time,
            success=False,
            failure_reason=str(getattr(exc, "detail", None) or exc),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "generation_type": "test_cases",
            },
        )
        raise


@router.post("/quality-check")
async def check_bug_quality(
    req: QualityCheckRequest,
    current_user: User = Depends(deps.get_current_user),
):
    """Score bug input quality from 0-100 with missing items and hints."""
    return score_bug_input(
        description=req.description,
        steps_to_reproduce=req.steps_to_reproduce,
        expected_result=req.expected_result,
        actual_result=req.actual_result,
        user_description=req.user_description,
        selected_text=req.selected_text,
    )


@router.post("/analyze-context")
async def analyze_context(
    req: StoryAnalysisRequest,
    current_user: User = Depends(deps.get_current_user),
):
    """Lightweight pre-generation story analysis."""
    analysis = analyze_story_context(
        summary=req.summary,
        description=req.description,
        acceptance_criteria=req.acceptance_criteria,
        issue_key=req.issue_key,
    )
    return {
        **analysis.model_dump(),
        "selected_categories": req.test_categories,
        "include_description": req.include_description,
    }


@router.post("/bulk/test-cases", response_model=BulkTestGenerationResponse)
async def generate_bulk_test_suites(
    request: Request,
    req: BulkTestGenerationRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    rate_limiter.check("ai.bulk_test_cases", str(current_user.id), limit=2, window_seconds=60)
    _require_ai_generation(db, current_user, "/bulk/test-cases")
    start_time = time.monotonic()
    try:
        response = await generate_bulk_test_suites_response(req, db, current_user)
        _audit_ai_generation(
            action="ai.bulk_test_cases",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="bulk_job",
            start_time=start_time,
            success=True,
            response_payload=response,
            output_count=sum(1 for item in response.results if item.ok),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "story_count": len(req.stories),
                "generation_type": "bulk_test_cases",
            },
        )
        return response
    except Exception as exc:
        _audit_ai_generation(
            action="ai.bulk_test_cases",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="bulk_job",
            start_time=start_time,
            success=False,
            failure_reason=str(getattr(exc, "detail", None) or exc),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "story_count": len(req.stories),
                "generation_type": "bulk_test_cases",
            },
        )
        raise


@router.post("/bulk/analyze", response_model=GapAnalysisResponse)
async def bulk_analyze_stories(
    request: Request,
    req: BulkAnalyzeRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    rate_limiter.check("ai.bulk_analyze", str(current_user.id), limit=2, window_seconds=60)
    _require_ai_generation(db, current_user, "/bulk/analyze")
    start_time = time.monotonic()
    try:
        response = await bulk_analyze_stories_response(req, db, current_user)
        _audit_ai_generation(
            action="ai.bulk_analyze",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="bulk_job",
            start_time=start_time,
            success=True,
            response_payload=response,
            output_count=len(response.bugs),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "story_count": len(req.stories),
                "generation_type": "bulk_analysis",
            },
        )
        return response
    except Exception as exc:
        _audit_ai_generation(
            action="ai.bulk_analyze",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="bulk_job",
            start_time=start_time,
            success=False,
            failure_reason=str(getattr(exc, "detail", None) or exc),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "story_count": len(req.stories),
                "generation_type": "bulk_analysis",
            },
        )
        raise


@router.post("/bulk/brd-compare", response_model=GapAnalysisResponse)
async def bulk_compare_brd(
    request: Request,
    req: BulkBrdCompareRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    rate_limiter.check("ai.bulk_brd_compare", str(current_user.id), limit=2, window_seconds=60)
    _require_ai_generation(db, current_user, "/bulk/brd-compare")
    start_time = time.monotonic()
    try:
        response = await bulk_compare_brd_response(req, db, current_user)
        _audit_ai_generation(
            action="ai.bulk_brd_compare",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="bulk_job",
            start_time=start_time,
            success=True,
            response_payload=response,
            output_count=len(response.bugs),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "story_count": len(req.stories),
                "generation_type": "brd_comparison",
            },
        )
        return response
    except Exception as exc:
        _audit_ai_generation(
            action="ai.bulk_brd_compare",
            request=request,
            req=req,
            db=db,
            current_user=current_user,
            generation_source="bulk_job",
            start_time=start_time,
            success=False,
            failure_reason=str(getattr(exc, "detail", None) or exc),
            extra={
                "jira_connection_id": req.jira_connection_id,
                "project_key": req.project_key,
                "issue_type_id": req.issue_type_id,
                "story_count": len(req.stories),
                "generation_type": "brd_comparison",
            },
        )
        raise


@router.post("/preview", response_model=PreviewPreparationResponse)
async def prepare_bug_preview(
    req: PreviewPreparationRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    require_workspace_permission(db, current_user, Action.PUBLISH)
    return prepare_bug_preview_response(req, db, current_user)


@router.post("/submit", response_model=SubmitBugsResponse)
async def submit_bugs(
    request: Request,
    req: SubmitBugsRequest,
    db: Session = Depends(deps.get_db),
    current_user: User = Depends(deps.get_current_user),
):
    rate_limiter.check("ai.submit", str(current_user.id), limit=10, window_seconds=60)
    require_workspace_permission(db, current_user, Action.PUBLISH)
    LimitChecker.check_and_increment(db, current_user.id, "/submit", 0)

    # Publish-time quality gate: block low-quality drafts unless explicitly forced.
    force = bool(getattr(req, "force_low_quality", False))
    low_quality = []
    for index, bug in enumerate(req.bugs):
        quality = score_bug_input(
            description=getattr(bug, "description", "") or "",
            steps_to_reproduce=getattr(bug, "steps_to_reproduce", "") or "",
            expected_result=getattr(bug, "expected_result", "") or "",
            actual_result=getattr(bug, "actual_result", "") or "",
            user_description=getattr(bug, "summary", "") or "",
        )
        if quality.score < 40:
            low_quality.append({
                "bug_index": index,
                "summary": getattr(bug, "summary", "") or "",
                "score": quality.score,
                "hints": quality.hints[:3],
            })
    if low_quality and not force:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "QUALITY_GATE_FAILED",
                "message": "One or more bugs scored below the publish quality threshold.",
                "user_action": "Improve the drafts or resubmit with force_low_quality=true.",
                "details": low_quality,
            },
        )

    return submit_bugs_response(request, req, db, current_user)
