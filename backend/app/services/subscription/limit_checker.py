from sqlalchemy.orm import Session
from datetime import datetime, timezone
from app.models.subscription import Subscription, PlanType
from app.models.usage import UsageLog
from fastapi import HTTPException

class LimitChecker:
    FREE_LIMIT = 5

    @staticmethod
    def get_or_create_subscription(db: Session, user_id: int) -> Subscription:
        sub = db.query(Subscription).filter(Subscription.user_id == user_id).first()
        if sub:
            return sub
        sub = Subscription(user_id=user_id, plan=PlanType.FREE, is_active=True)
        db.add(sub)
        db.commit()
        db.refresh(sub)
        return sub

    @staticmethod
    def _effective_plan(sub: Subscription) -> PlanType:
        return sub.plan if sub.is_active else PlanType.FREE

    @staticmethod
    def _month_start() -> datetime:
        now = datetime.now(timezone.utc)
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    @staticmethod
    def monthly_usage_count(db: Session, user_id: int) -> int:
        return db.query(UsageLog).filter(
            UsageLog.user_id == user_id,
            UsageLog.created_at >= LimitChecker._month_start(),
        ).count()

    @staticmethod
    def check_allowed(db: Session, user_id: int):
        sub = LimitChecker.get_or_create_subscription(db, user_id)
        if LimitChecker._effective_plan(sub) != PlanType.FREE:
            return

        usage_count = LimitChecker.monthly_usage_count(db, user_id)
        if usage_count >= LimitChecker.FREE_LIMIT:
            raise HTTPException(
                status_code=402,
                detail={
                    "code": "SUBSCRIPTION_LIMIT_REACHED",
                    "message": "Free tier limit reached. Please upgrade to Pro.",
                    "limit": LimitChecker.FREE_LIMIT,
                },
            )

    @staticmethod
    def record_usage(db: Session, user_id: int, endpoint: str, tokens: int = 0):
        usage = UsageLog(user_id=user_id, endpoint=endpoint, tokens_used=tokens)
        db.add(usage)
        db.commit()

    @staticmethod
    def check_and_increment(db: Session, user_id: int, endpoint: str, tokens: int = 0):
        """Atomically reserve a free-tier usage slot (best-effort lock via subscription row)."""
        sub = LimitChecker.get_or_create_subscription(db, user_id)
        if LimitChecker._effective_plan(sub) != PlanType.FREE:
            LimitChecker.record_usage(db, user_id, endpoint, tokens)
            return

        # Lock the subscription row to serialize concurrent free-tier increments.
        locked = (
            db.query(Subscription)
            .filter(Subscription.user_id == user_id)
            .with_for_update()
            .first()
        )
        if locked is None:
            locked = LimitChecker.get_or_create_subscription(db, user_id)

        usage_count = LimitChecker.monthly_usage_count(db, user_id)
        if usage_count >= LimitChecker.FREE_LIMIT:
            raise HTTPException(
                status_code=402,
                detail={
                    "code": "SUBSCRIPTION_LIMIT_REACHED",
                    "message": "Free tier limit reached. Please upgrade to Pro.",
                    "limit": LimitChecker.FREE_LIMIT,
                },
            )

        usage = UsageLog(user_id=user_id, endpoint=endpoint, tokens_used=tokens)
        db.add(usage)
        db.commit()
