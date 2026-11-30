from dataclasses import dataclass

from junction.records import (
    Dispatch,
    JunctionVisit,
    read_dispatch,
    read_issue,
    read_ticket,
    store_dispatch,
)
from layout.editions import get_edition
from layout.passages import has_open_passage
from routes.opening import get_open_session
from routes.stops import advance_stop_cursor
from visits.admission import admit_from_card
from visits.departure import check_departure_ready, get_departure, record_departure
from visits.guidance import get_public_next, validate_public_step
from visits.journal import VisitProgress, VisitStep, append_step, store_progress


class VisitConflict(RuntimeError):
    pass


class VisitPending(RuntimeError):
    """A start original exists but cannot be verified yet; retry unchanged."""

    def __init__(self, payload):
        super().__init__('start original cannot be verified yet')
        self.payload = payload


@dataclass(frozen=True)
class VisitResult:
    card_id: str
    position: str
    seq: int
    visited_stops: tuple[str, ...]
    next: str | None
    departed: bool
    junction_visit: JunctionVisit | None = None

    def to_payload(self):
        payload = {
            'card_id': self.card_id,
            'position': self.position,
            'seq': self.seq,
            'visited_stops': list(self.visited_stops),
            'next': self.next,
            'departed': self.departed,
        }
        if self.junction_visit is not None:
            payload['junction_visit'] = self.junction_visit.to_payload()
        return payload


def _move(connection, view, previous, target, session, edition):
    commitment = view.commitment.stops
    cursor = advance_stop_cursor(commitment.stops, previous.stop_cursor, target)
    progress = VisitProgress(view.card_id, target, previous.seq + 1, cursor)
    departed = check_departure_ready(progress, commitment.exit, len(commitment.stops))
    if target == commitment.exit and not departed:
        raise VisitConflict('exit reached with mandatory stops still outstanding')
    next_node = None if departed else get_public_next(edition, session, target)

    append_step(connection, VisitStep(view.card_id, progress.seq, previous.position, target, cursor))
    store_progress(connection, progress)
    if departed:
        record_departure(connection, progress)
    return VisitResult(view.card_id, target, progress.seq, commitment.stops[:cursor],
                       next_node, departed)


def _dispatch_from_junction(connection, view, previous, target, start_id, turnout):
    """Advance across the junction on a verifiable start original."""
    # A settled arrival report is final: replay it whatever else has happened.
    settled = read_dispatch(connection, start_id)
    if settled is not None:
        if settled.session_id != view.session_id or settled.card_id != view.card_id \
                or settled.target != target:
            raise VisitConflict('start original belongs to another arrival')
        return VisitResult(
            settled.payload['card_id'], settled.payload['position'], settled.payload['seq'],
            tuple(settled.payload['visited_stops']), settled.payload['next'],
            settled.payload['departed'],
            JunctionVisit.from_payload(settled.payload['junction_visit'])
            if settled.payload.get('junction_visit') else None,
        )

    ticket = read_ticket(connection, start_id)
    if ticket is None:
        raise VisitPending({'start_id': start_id})

    if ticket.status in ('abandoned', 'expired'):
        raise VisitConflict('start original is no longer valid')
    if ticket.status == 'prepared':
        raise VisitPending({'start_id': start_id, 'status': 'prepared'})
    if ticket.session_id != view.session_id or ticket.card_id != view.card_id:
        raise VisitConflict('start original does not match this card')
    if previous.position != turnout.junction or previous.seq != ticket.arrival_seq:
        raise VisitConflict('start original is for a different junction arrival')
    if target != ticket.start_next:
        raise VisitConflict('start original leads in another direction')

    edition = get_edition(connection, view.commitment.edition_id)
    if not has_open_passage(edition.passages, previous.position, target):
        raise VisitConflict(f'no open direct passage from {previous.position} to {target}')
    session = get_open_session(connection, view.session_id)

    commitment = view.commitment.stops
    cursor = advance_stop_cursor(commitment.stops, previous.stop_cursor, target)
    progress = VisitProgress(view.card_id, target, previous.seq + 1, cursor)
    departed = check_departure_ready(progress, commitment.exit, len(commitment.stops))
    if target == commitment.exit and not departed:
        raise VisitConflict('exit reached with mandatory stops still outstanding')
    next_node = None if departed else get_public_next(edition, session, target)

    append_step(connection, VisitStep(view.card_id, progress.seq, previous.position, target, cursor))
    store_progress(connection, progress)
    if departed:
        record_departure(connection, progress)
    result = VisitResult(view.card_id, target, progress.seq, commitment.stops[:cursor],
                         next_node, departed)
    store_dispatch(connection, Dispatch(start_id, view.session_id, view.card_id,
                                        ticket.arrival_seq, target, result.to_payload()))
    return result


def advance_visit(connection, card_id, target, start_id=None):
    view, previous = admit_from_card(connection, card_id)
    turnout = read_issue(connection, view.session_id)

    if start_id is not None:
        if turnout is None:
            raise VisitConflict('this session has no trial turnout')
        return _dispatch_from_junction(connection, view, previous, target, start_id, turnout)

    if get_departure(connection, card_id) is not None:
        raise VisitConflict('card has already departed')
    session = get_open_session(connection, view.session_id)
    edition = get_edition(connection, view.commitment.edition_id)

    if turnout is not None and previous.position == turnout.junction:
        raise VisitConflict('leaving the junction requires a start original')

    validate_public_step(edition, session, previous.position, target)
    result = _move(connection, view, previous, target, session, edition)
    if turnout is not None and target == turnout.junction:
        return VisitResult(result.card_id, result.position, result.seq, result.visited_stops,
                           None, False, JunctionVisit(view.session_id, card_id, result.seq))
    return result
