from datetime import datetime, timedelta, timezone

from backend.database.models import CalendarEventDraft, Opportunity
from backend.database.session import init_db, session_scope
from backend.integrations.calendar import service


def test_deadline_workflow_is_registered():
    from backend.automation import scheduler, workflows
    workflows.register_all()
    assert scheduler.WORKFLOWS['prepare_internship_calendar_drafts'] is service.prepare_internship_deadline_drafts


def test_scheduled_job_executes_the_registered_workflow(monkeypatch):
    from backend.automation import scheduler, workflows
    from backend.database.models import ScheduledJob
    init_db()
    with session_scope() as session:
        session.add(ScheduledJob(name='test_internship_calendar', schedule='manual',
                                 workflow='prepare_internship_calendar_drafts', enabled=True))
    monkeypatch.setattr(service, '_service', lambda: (_ for _ in ()).throw(AssertionError('external call')))
    workflows.register_all()
    result = scheduler.run_job('test_internship_calendar')
    assert result['ok'] is True
    assert result['external_writes'] is False


def test_automatic_drafts_are_local_deduplicated_and_respect_deletion(monkeypatch):
    init_db()
    monkeypatch.setattr(service, "_service", lambda: (_ for _ in ()).throw(AssertionError("external call")))
    future = datetime.now(timezone.utc) + timedelta(days=5)
    with session_scope() as session:
        session.add_all([
            Opportunity(dedup_key="automation-genuine", title="Synthetic Example Intern", company="Example", source="manual", deadline=future),
            Opportunity(dedup_key="automation-demo", title="Demo Intern", source="synthetic_fixture", deadline=future),
            Opportunity(dedup_key="automation-expired", title="Expired Intern", source="manual", deadline=future - timedelta(days=10)),
            Opportunity(dedup_key="automation-role", title="Engineer", source="manual", deadline=future),
            Opportunity(dedup_key="automation-no-date", title="Undated Internship", source="manual"),
        ])
    result = service.prepare_internship_deadline_drafts()
    assert result == {"ok": True, "created": 1, "external_writes": False}
    drafts = [d for d in service.draft_list() if d["title"].startswith("Application deadline: Synthetic Example")]
    assert len(drafts) == 1
    assert drafts[0]["status"] == "draft"
    assert "placeholder" in drafts[0]["notes"]
    assert service.prepare_internship_deadline_drafts()["created"] == 0
    assert service.draft_delete(drafts[0]["id"])
    assert service.prepare_internship_deadline_drafts()["created"] == 0


def test_existing_opportunity_draft_is_not_duplicated():
    init_db()
    with session_scope() as session:
        opp = Opportunity(dedup_key="automation-existing", title="Existing Internship", source="manual", deadline=datetime.now(timezone.utc) + timedelta(days=7))
        session.add(opp)
        session.flush()
        session.add(CalendarEventDraft(title="Existing", event_date="2099-01-01", start_time="10:00", end_time="10:30", timezone="UTC", source_type="opportunity", source_ref=str(opp.id)))
    assert service.prepare_internship_deadline_drafts()["created"] == 0
