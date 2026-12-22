from fastapi import HTTPException

from server.core.database import one


def locked_workflow(c, wid):
    return one(
        c,
        """SELECT clock_timestamp() AS instant FROM workflows w
        JOIN skills s ON w.skill_id=s.id WHERE w.id=%s FOR UPDATE OF w""",
        wid,
    )


def lock_idle(c, wid):
    locked_workflow(c, wid)
    if c.execute(
        """SELECT 1 FROM runs WHERE workflow_id=%s
           AND status IN ('queued','running','awaiting_approval') LIMIT 1""",
        (wid,),
    ).fetchone():
        raise HTTPException(
            409, "Wait for active jobs and approval requests to finish or cancel them first."
        )
