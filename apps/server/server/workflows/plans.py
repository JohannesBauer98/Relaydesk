"""Workflow-owned plans use the existing instruction and worker protocol."""

from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from server.skills import export as skill_files
from server.core.audit import audit
from server.core.database import digest, one


def current_skill(c, wid):
    return one(
        c,
        """SELECT s.* FROM skills s JOIN workflows w ON w.skill_id=s.id
           WHERE w.id=%s FOR UPDATE OF s""",
        wid,
    )


def remove_plan(c, old):
    if old["plan"] is not None:
        c.execute("DELETE FROM skills WHERE id=%s", (old["id"],))
        skill_files.remove_skill(old["id"])


def save_plan(c, data, old, actor):
    if not data.plan:
        skill = one(
            c, "SELECT kind,plan FROM skills WHERE id=%s FOR SHARE", data.skill_id
        )
        if skill["kind"] != "computer" or skill["plan"] is not None:
            raise HTTPException(409, "Choose standalone Computer Use instructions")
        return data.skill_id

    values = (data.plan.instructions(), Jsonb(data.plan.model_dump()), data.name)
    if old and old["plan"] is not None:
        row = one(
            c,
            """UPDATE skills SET instructions=%s,plan=%s,description=%s
               WHERE id=%s RETURNING *""",
            *values,
            old["id"],
        )
    else:
        # Never change a shared legacy skill when editing one of its workflows.
        row = one(
            c,
            """INSERT INTO skills(instructions,plan,description,name,kind)
               VALUES(%s,%s,%s,%s,'computer') RETURNING *""",
            *values,
            f"workflow-{uuid4()}",
        )
    audit(
        c,
        actor,
        "workflow.steps_saved",
        row["id"],
        version=digest(row["instructions"]),
        previous_version=digest(old["instructions"]) if old else None,
        step_count=len(data.plan.steps),
    )
    return row["id"]
