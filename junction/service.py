"""On-site handling at a trial turnout's junction desk."""
from cards.lookup import find_card
from junction.records import (
    JunctionConflict,
    JunctionPending,
    JunctionVisit,
    Ticket,
    TurnoutDetail,
    UnknownTicket,
    arrival_tickets,
    current_policy,
    expire_unstarted,
    find_flip_by_request,
    read_flip,
    read_install,
    read_issue,
    read_ticket,
    set_ticket_status,
    store_flip,
    store_install,
    store_ticket,
    unstarted_tickets,
)
from layout.nodes import require_node_id
from routes.opening import get_open_session
from visits.admission import UnknownCard, project_entry
from visits.departure import get_departure
from visits.journal import read_progress


def install_turnout(connection, payload):
    raw = payload.get('turnout') if isinstance(payload, dict) else None
    if raw is None:
        raise JunctionConflict('a turnout original is required')
    detail = TurnoutDetail.from_payload(raw)
    get_open_session(connection, detail.session_id)
    issued = read_issue(connection, detail.session_id)
    if issued is None or issued != detail:
        raise JunctionConflict('turnout does not match the one issued at opening')
    installed = read_install(connection, detail.session_id)
    if installed is not None and installed != detail:
        raise JunctionConflict('a different turnout is already installed for this session')
    if installed is None:
        store_install(connection, detail)
    return {'turnout': detail.to_payload(), 'policy': current_policy()}


def _prepare_response(ticket_id, visit, direction):
    return {
        'ticket_id': ticket_id,
        'junction_visit': visit.to_payload(),
        'next': direction,
        'policy': current_policy(),
    }


def _require_junction_arrival(connection, visit):
    get_open_session(connection, visit.session_id)
    record = find_card(connection, visit.card_id)
    if record is None:
        raise UnknownCard(f'unknown card: {visit.card_id}')
    if record.view.session_id != visit.session_id:
        raise JunctionConflict('card does not belong to this session')
    if get_departure(connection, visit.card_id) is not None:
        raise JunctionConflict('card has already departed')
    progress = read_progress(connection, visit.card_id) or project_entry(record.view)
    return progress


def effective_direction(connection, session_id, installed):
    if read_flip(connection, session_id) is not None:
        return installed.alternate
    return installed.initial


def prepare_ticket(connection, payload):
    if not isinstance(payload, dict):
        raise ValueError('a JSON request object is required')
    ticket_id = require_node_id(payload.get('ticket_id'), 'ticket_id')
    visit = JunctionVisit.from_payload(payload.get('junction_visit'))

    existing = read_ticket(connection, ticket_id)
    if existing is not None:
        if existing.visit() != visit:
            raise JunctionConflict('ticket_id already belongs to another junction visit')
        return _prepare_response(existing.ticket_id, existing.visit(), existing.direction)

    get_open_session(connection, visit.session_id)
    installed = read_install(connection, visit.session_id)
    if installed is None:
        raise JunctionConflict('this session has no installed turnout')
    progress = _require_junction_arrival(connection, visit)
    if progress.position != installed.junction or progress.seq != visit.seq:
        raise JunctionConflict('junction_visit does not match the card at the junction')

    direction = effective_direction(connection, visit.session_id, installed)
    store_ticket(connection, Ticket(ticket_id, visit.session_id, visit.card_id, visit.seq,
                                    direction, 'prepared', None))
    return _prepare_response(ticket_id, visit, direction)


def _require_ticket(connection, ticket_id):
    key = require_node_id(ticket_id, 'ticket_id')
    ticket = read_ticket(connection, key)
    if ticket is None:
        raise UnknownTicket(f'unknown junction ticket: {key}')
    return ticket


def start_ticket(connection, payload):
    if not isinstance(payload, dict):
        raise ValueError('a JSON request object is required')
    ticket_id = require_node_id(payload.get('ticket_id'), 'ticket_id')
    target = require_node_id(payload.get('next'), 'next')
    ticket = _require_ticket(connection, ticket_id)
    if ticket.status == 'started':
        if ticket.start_next != target:
            raise JunctionConflict('ticket has already started in another direction')
        return ticket.started_payload()
    if ticket.status in ('abandoned', 'expired'):
        raise JunctionConflict('ticket can no longer start')
    if ticket.direction != target:
        raise JunctionConflict('start direction does not match the preparation')
    if any(other.status == 'started' for other in arrival_tickets(
            connection, ticket.session_id, ticket.card_id, ticket.arrival_seq)):
        raise JunctionConflict('this junction arrival already has a start original')
    set_ticket_status(connection, ticket_id, 'started', target)
    return read_ticket(connection, ticket_id).started_payload()


def abandon_ticket(connection, payload):
    if not isinstance(payload, dict):
        raise ValueError('a JSON request object is required')
    ticket_id = require_node_id(payload.get('ticket_id'), 'ticket_id')
    ticket = _require_ticket(connection, ticket_id)
    if ticket.status == 'abandoned':
        return {'ticket_id': ticket.ticket_id, 'status': 'abandoned'}
    if ticket.status in ('started', 'expired'):
        raise JunctionConflict('ticket cannot be abandoned in its current state')
    set_ticket_status(connection, ticket_id, 'abandoned', None)
    return {'ticket_id': ticket.ticket_id, 'status': 'abandoned'}


def _flip_response(session_id, request_id, target):
    return {'session_id': session_id, 'request_id': request_id, 'next': target,
            'policy': current_policy()}


def flip_turnout(connection, payload):
    if not isinstance(payload, dict):
        raise ValueError('a JSON request object is required')
    session_id = payload.get('session_id')
    if type(session_id) is not int or session_id <= 0:
        raise ValueError('session_id must be a positive integer identifier')
    request_id = require_node_id(payload.get('request_id'), 'request_id')
    get_open_session(connection, session_id)
    installed = read_install(connection, session_id)
    if installed is None:
        raise JunctionConflict('this session has no installed turnout')

    current = read_flip(connection, session_id)
    if current is not None:
        if current[0] != request_id:
            raise JunctionConflict('this session has already flipped')
        return _flip_response(session_id, request_id, current[1])
    owner = find_flip_by_request(connection, request_id)
    if owner is not None and owner != session_id:
        raise JunctionConflict('request_id already belongs to another flip')

    if current_policy() == 'honor_preparation':
        pending = unstarted_tickets(connection, session_id)
        if pending:
            raise JunctionPending({'session_id': session_id, 'request_id': request_id,
                                   'policy': current_policy(), 'pending_tickets': list(pending)})
    else:
        expire_unstarted(connection, session_id)
    store_flip(connection, session_id, request_id, installed.alternate)
    return _flip_response(session_id, request_id, installed.alternate)


def read_start(connection, start_id):
    ticket = read_ticket(connection, require_node_id(start_id, 'start_id'))
    if ticket is None:
        raise UnknownTicket(f'unknown junction ticket: {start_id}')
    if ticket.status == 'started':
        return ticket.started_payload(), 200
    if ticket.status == 'prepared':
        raise JunctionPending({'start_id': ticket.ticket_id, 'status': 'prepared'})
    raise JunctionConflict('ticket has no valid start original')
