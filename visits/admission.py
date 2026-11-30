from cards.lookup import find_card
from routes.stops import advance_stop_cursor
from visits.departure import check_departure_ready, record_departure
from visits.journal import VisitProgress, read_progress, store_progress


class UnknownCard(LookupError):
    pass


def project_entry(view):
    commitment = view.commitment.stops
    cursor = advance_stop_cursor(commitment.stops, 0, commitment.entry)
    return VisitProgress(view.card_id, commitment.entry, 0, cursor)


def admit_from_card(connection, card_id):
    record = find_card(connection, card_id)
    if record is None:
        raise UnknownCard(f'unknown card: {card_id}')
    progress = read_progress(connection, card_id)
    if progress is None:
        progress = project_entry(record.view)
    return record.view, progress


def record_zero_step_visit(connection, view):
    progress = project_entry(view)
    commitment = view.commitment.stops
    if not check_departure_ready(progress, commitment.exit, len(commitment.stops)):
        raise ValueError('zero-step commitment cannot depart at the entry')
    store_progress(connection, progress)
    return record_departure(connection, progress)
