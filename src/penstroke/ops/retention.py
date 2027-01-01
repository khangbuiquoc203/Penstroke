"""Delete what is older than its period. Run once a day, by an account that can only delete."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from uuid import UUID

    from psycopg import AsyncConnection

    from penstroke.core.database import Database

_QUESTIONS = "90 days"
_REPLACED_HANDBOOK = "1 hour"  # much longer than a turn, which may still be reading it
_PROPOSALS = "1 year"
_HISTORY = "7 years"

_OLD_TURNS = f"SELECT turn_id FROM turn WHERE created_at < now() - interval '{_QUESTIONS}'"  # noqa: S608
_REPLACED = f"""
    SELECT version_id FROM handbook_version AS old WHERE EXISTS (
        SELECT FROM handbook_version AS newer WHERE newer.published_at > old.published_at
        AND newer.published_at < now() - interval '{_REPLACED_HANDBOOK}'
    )
"""  # noqa: S608

# In this order, because later rows are what earlier ones refer to. The wall limits each statement
# to one company. The queues have no wall, so there the company is named.
_STEPS = {
    "turn_queue": f"company_id = %(company)s AND turn_id IN ({_OLD_TURNS})",
    "turn_result": f"turn_id IN ({_OLD_TURNS})",
    "turn_pin": f"turn_id IN ({_OLD_TURNS})",
    "turn": f"created_at < now() - interval '{_QUESTIONS}'",
    "message": f"""created_at < now() - interval '{_QUESTIONS}' AND NOT EXISTS (
        SELECT FROM turn WHERE (turn.person_no, turn.message_id)
            = (message.person_no, message.message_id))""",
    "conversation": f"""created_at < now() - interval '{_QUESTIONS}' AND NOT EXISTS (
        SELECT FROM message WHERE (message.person_no, message.conversation_id)
            = (conversation.person_no, conversation.conversation_id))""",
    "company_usage": f"day < (now() - interval '{_QUESTIONS}')::date",
    "passage": f"version_id IN ({_REPLACED})",
    "handbook_version": f"version_id IN ({_REPLACED})",
    # A decision whose action still waits stays, and so does its proposal.
    "decision": f"""decided_at < now() - interval '{_PROPOSALS}' AND NOT EXISTS (
        SELECT FROM action_queue WHERE (action_queue.company_id, action_queue.decision_id)
            = (decision.company_id, decision.decision_id))""",
    "proposal": f"""created_at < now() - interval '{_PROPOSALS}' AND NOT EXISTS (
        SELECT FROM decision WHERE decision.proposal_id = proposal.proposal_id)""",
    "action": f"acted_at < now() - interval '{_HISTORY}'",
    "audit_entry": f"acted_at < now() - interval '{_HISTORY}'",
}


async def delete_old(database: Database, company_id: UUID) -> dict[str, int] | None:
    """Delete one company's old rows, all or none. Return how many of each table.

    Return None if there is no such company.
    """
    async with database.session(company_id) as connection:
        if not await exists(connection):
            return None
        return {
            table: await delete(connection, table, chosen, company=company_id)
            for table, chosen in _STEPS.items()
        }


async def exists(connection: AsyncConnection) -> bool:
    """Say whether the session's company is in the database."""
    found = await connection.execute("SELECT company_id FROM company")
    return await found.fetchone() is not None


async def delete(connection: AsyncConnection, table: str, chosen: str, **values: UUID | int) -> int:
    """Delete rows of one table, and return how many. Both texts come from this package only."""
    done = await connection.execute(f"DELETE FROM {table} WHERE {chosen}".encode(), values)  # noqa: S608
    return done.rowcount
