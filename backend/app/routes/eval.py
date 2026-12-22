"""Evaluation token endpoint for automated assessment harnesses."""

from fastapi import APIRouter, Depends
from pymongo.database import Database

from app.core.database import get_database
from app.models.user import EvalTokenRequest, EvalTokenResponse
from app.services.auth_service import create_eval_user_token

router = APIRouter(prefix="/api/eval", tags=["Eval"])


@router.post(
    "/token",
    response_model=EvalTokenResponse,
    summary="Create a fresh evaluation user and return a JWT token",
)
def issue_eval_token(
    payload: EvalTokenRequest,
    db: Database = Depends(get_database),
) -> EvalTokenResponse:
    """Create a fresh user with the requested profile and return a Bearer JWT."""
    return create_eval_user_token(db, payload)
