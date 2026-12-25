"""Phase 6D — Reply-triggered Interview & Lab-Meeting Prep Dossier package."""
from backend.agents.prep_dossier.calendar_stager import stage_calendar_prep_blocks
from backend.agents.prep_dossier.generator import (
    extract_event_datetime,
    generate_job_interview_dossier,
    generate_lab_meeting_dossier,
    safe_zoneinfo,
    serialize_dossier,
)

__all__ = [
    "extract_event_datetime",
    "generate_job_interview_dossier",
    "generate_lab_meeting_dossier",
    "safe_zoneinfo",
    "serialize_dossier",
    "stage_calendar_prep_blocks",
]
