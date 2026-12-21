from fastapi import HTTPException

from server import triggers


def lock_idle(c, wid):
    triggers.locked_workflow(c, wid)
    if c.execute(
        """SELECT 1 FROM runs WHERE workflow_id=%s
           AND status IN ('queued','running') LIMIT 1""",
        (wid,),
    ).fetchone():
        raise HTTPException(
            409, "Wait for queued and running jobs to finish or cancel them first."
        )
