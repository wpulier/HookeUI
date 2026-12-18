"""Explicit recovery of a single stopped attempt. Reading a receipt never starts work."""
import hashlib

from .manager import engine_key_refusal
from .policy import ResearchRefused
from . import study_researchers


def stopped(built, rid, session, run):
    researcher = built.research.sessions.get(rid)
    if (not researcher or researcher.sitting != session or built.day.sid != session
            or (researcher.recovery() or {}).get('runId') != run):
        raise ResearchRefused('This interrupted run has changed. Check its current progress.', next='open Researchers and review the latest run')
    return researcher


async def continue_work(built, rid, session, run, origin):
    researcher = stopped(built, rid, session, run)
    if built.day.local_only:
        raise ResearchRefused('This Project is local only.', next='review this Project’s cloud settings')
    missing = engine_key_refusal(getattr(built.hub.settings, 'research', None))
    if missing:
        raise missing
    if researcher.recovery()['study'] != origin.get('study'):
        raise ResearchRefused('Check the original Study before resuming.', next='open the Study that started this researcher')
    question = 'Resume from the saved evidence and finish the original request. Leave unresolved actions for review.'
    return await built.research.followup(rid, question, mode='continue', words=question, confirmed=True,
        origin={**origin, 'resumeOf': run}, effort=researcher.effort)


async def recover(built, *, rid, session, run, action, maximum):
    if (not all(type(item) is str and item for item in (rid, session, run))
            or action not in ('resume', 'stop') or type(maximum) not in (int, float)):
        raise ValueError('Choose an interrupted researcher and an action.')
    manager = built.research
    current = manager.sessions.get(rid)
    if current and current.sitting == session and action == 'resume':
        for key, usage in current.usage_runs.items():
            if (usage.get('job', {}).get('origin') or {}).get('resumeOf') == run:
                return {'researcher': rid, 'runId': key, 'existing': True}
    researcher = stopped(built, rid, session, run)
    if action == 'stop':
        previous = researcher.status, researcher.step
        researcher.status, researcher.step = 'cancelled', 'Stopped after interruption'
        try:
            manager._save(researcher)
        except Exception:
            researcher.status, researcher.step = previous
            raise
        manager._changed(researcher)
        return {'researcher': rid, 'stopped': True}
    if maximum != researcher.wire()['cap']:
        raise ResearchRefused('The price changed. Review the current limit.', next='review the new cost before resuming')
    study = researcher.recovery()['study']
    if study:
        # New, bounded allowance. The old reservation belongs only to its own attempt.
        request = 'resume-' + hashlib.sha256(f'{rid}/{run}'.encode()).hexdigest()
        return await study_researchers.start(built, study, session, request=request, effort=researcher.effort,
            brief='Resume from saved evidence', resume=(rid, run))
    result = await continue_work(built, rid, session, run, {'channel':'studio'})
    return {'researcher': rid, 'runId': result._attempt.id}
