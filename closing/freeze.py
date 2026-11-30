import json
from dataclasses import asdict

from closing.eligibility import check_eligibility
from closing.history import FrozenReport, find_session_report
from closing.reconcile import reconcile_session
from routes.opening import get_open_session


def build_report_snapshot(session, reconciled):
    cards = []
    for item in reconciled:
        commitment = item.original.commitment.stops
        cards.append({
            'card': item.original.to_payload(),
            'walk': [commitment.entry, *(step.target for step in item.steps)],
            'steps': [asdict(step) for step in item.steps],
            'visited_stops': list(commitment.stops[:item.progress.stop_cursor]),
            'departure': asdict(item.departure),
        })
    return {
        'report_id': f'R{session.session_id:06d}',
        'session_id': session.session_id,
        'route_id': session.route_id,
        'cards': cards,
    }


def close_gallery(connection, session_id):
    original = find_session_report(connection, session_id)
    if original is not None:
        return original
    session = get_open_session(connection, session_id)
    cards = reconcile_session(connection, session_id)
    check_eligibility(cards).require_ready()
    snapshot = build_report_snapshot(session, cards)
    report_id = snapshot['report_id']
    connection.execute(
        'INSERT INTO frozen_reports (report_id, session_id, snapshot) VALUES (?, ?, ?)',
        (report_id, session_id, json.dumps(snapshot, ensure_ascii=False, sort_keys=True)),
    )
    return FrozenReport(report_id, session_id, snapshot)
