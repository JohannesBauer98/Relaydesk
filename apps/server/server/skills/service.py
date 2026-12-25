from fastapi import HTTPException

from server.skills import export as skill_files
from server.core.audit import audit
from server.workflows.versions import record
from server.core.database import digest, one, pool


def save_skill(data, actor, sid=None):
    with pool.connection() as c:
        values = (data.name, data.kind, data.instructions, data.description)
        if sid is None:
            row = one(
                c,
                """INSERT INTO skills(name,kind,instructions,description)
                   VALUES(%s,%s,%s,%s) RETURNING *""",
                *values,
            )
            action = "skill.created"
        else:
            old = one(
                c,
                "SELECT kind,name,instructions,description,plan FROM skills WHERE id=%s FOR UPDATE",
                sid,
            )
            if old["plan"] is not None:
                raise HTTPException(409, "Edit these steps in the workflow")
            if old["kind"] != data.kind:
                raise HTTPException(409, "Retired skill. Create a new skill.")
            if c.execute(
                """SELECT 1 FROM runs r JOIN workflows w ON r.workflow_id=w.id
                   WHERE w.skill_id=%s AND r.status IN ('queued','running','awaiting_approval') LIMIT 1""",
                (sid,),
            ).fetchone():
                raise HTTPException(409, "Wait for queued and running jobs to finish")
            row = one(
                c,
                """UPDATE skills SET name=%s,kind=%s,instructions=%s,description=%s
                   WHERE id=%s RETURNING *""",
                *values,
                sid,
            )
            action = "skill.updated"
            for flow in c.execute("SELECT id FROM workflows WHERE skill_id=%s ORDER BY id FOR UPDATE", (sid,)):
                record(c, flow["id"], actor, "Updated shared instructions")
        audit(
            c,
            actor,
            action,
            row["id"],
            kind=row["kind"],
            changed_fields=[
                key
                for key in ("name", "instructions", "description")
                if sid is None or old[key] != row[key]
            ],
            previous_version=digest(old["instructions"]) if sid else None,
            version=digest(row["instructions"]),
        )
        skill_files.write_skill(row)
        return row


def delete_skill(sid, u):
    with pool.connection() as c:
        one(c, "SELECT id FROM skills WHERE id=%s FOR UPDATE", sid)
        if c.execute("SELECT 1 FROM workflows WHERE skill_id=%s", (sid,)).fetchone():
            raise HTTPException(409, "A workflow still uses this skill")
        c.execute("DELETE FROM skills WHERE id=%s", (sid,))
        audit(c, u["username"], "skill.deleted", sid)
        skill_files.remove_skill(sid)
        return {"id": sid}
