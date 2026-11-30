from cards.lookup import CardRecord, find_by_request, store_card
from cards.numbering import allocate_card_number
from cards.print_view import render_paper_card
from closing.history import find_session_report
from routes.commitments import get_route_commitment
from routes.opening import SessionNotFound, get_open_session
from visits.admission import record_zero_step_visit


class CardIssueConflict(RuntimeError):
    pass


def issue_card(connection, session_id, request_id, batch='default'):
    previous = find_by_request(connection, request_id)
    if previous is not None:
        if (previous.view.session_id, previous.view.batch) != (session_id, batch):
            raise CardIssueConflict('request_id already belongs to a different card request')
        return previous.view
    if batch != 'default':
        raise CardIssueConflict('this session issues only the default batch')
    try:
        session = get_open_session(connection, session_id)
    except SessionNotFound as error:
        raise CardIssueConflict('session has not opened') from error
    if find_session_report(connection, session_id) is not None:
        raise CardIssueConflict('session has closed')

    commitment = get_route_commitment(connection, session.route_id)
    number, card_id = allocate_card_number(connection)
    view = render_paper_card(card_id, request_id, session_id, batch, commitment)
    store_card(connection, CardRecord(number, view))
    if len(commitment.path) == 1:
        record_zero_step_visit(connection, view)
    return view
