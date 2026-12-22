from brief_to_ad.db import Database


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    """Every paid call goes through here: check before the call, record once it is made."""

    def __init__(self, db: Database, job_id: str, per_job: float, per_month: float):
        self.db = db
        self.job_id = job_id
        self.per_job = per_job
        self.per_month = per_month

    def check(self, usd: float) -> None:
        job, month = self.db.spent(self.job_id), self.db.spent_this_month()
        if job + usd > self.per_job:
            raise BudgetExceeded(
                f"{self.job_id} has spent ${job:.2f}, and ${usd:.2f} more would pass its "
                f"${self.per_job:.2f} limit"
            )
        if month + usd > self.per_month:
            raise BudgetExceeded(
                f"${month:.2f} spent this month, and ${usd:.2f} more would pass the "
                f"${self.per_month:.2f} limit"
            )

    def record(self, provider: str, detail: str, usd: float) -> None:
        self.db.add_cost(self.job_id, provider, detail, usd)
