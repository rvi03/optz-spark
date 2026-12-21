"""Database session, ORM models, and repository exports."""

from optz_spark.db.models import (
    AskAIMessageRecord,
    Base,
    EvalRunRecord,
    ProceduralPlaybookRecord,
    SparkRunRecord,
)
from optz_spark.db.repository import (
    clear_ask_ai_messages,
    create_run_record,
    get_latest_eval_scorecard,
    get_run_record,
    list_ask_ai_messages,
    list_run_records,
    list_verified_playbooks,
    save_ask_ai_message,
    save_eval_scorecard,
    save_verified_playbook,
    update_run_stage,
)
from optz_spark.db.session import configure_database, get_engine, session_scope

__all__ = [
    "AskAIMessageRecord",
    "Base",
    "EvalRunRecord",
    "ProceduralPlaybookRecord",
    "SparkRunRecord",
    "clear_ask_ai_messages",
    "configure_database",
    "create_run_record",
    "get_engine",
    "get_latest_eval_scorecard",
    "get_run_record",
    "list_ask_ai_messages",
    "list_run_records",
    "list_verified_playbooks",
    "save_ask_ai_message",
    "save_eval_scorecard",
    "save_verified_playbook",
    "session_scope",
    "update_run_stage",
]
