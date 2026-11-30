from dataclasses import asdict, dataclass

from layout.editions import get_edition
from routes.opening import get_open_session
from routes.stops import advance_stop_cursor
from visits.admission import admit_from_card
from visits.departure import check_departure_ready, get_departure, record_departure
from visits.guidance import get_public_next, validate_public_step
from visits.journal import VisitProgress, VisitStep, append_step, store_progress


class VisitConflict(RuntimeError):
    pass


@dataclass(frozen=True)
class VisitResult:
    card_id: str
    position: str
    seq: int
    visited_stops: tuple[str, ...]
    next: str | None
    departed: bool

    def to_payload(self):
        payload = asdict(self)
        payload['visited_stops'] = list(self.visited_stops)
        return payload


def advance_visit(connection, card_id, target):
    view, previous = admit_from_card(connection, card_id)
    if get_departure(connection, card_id) is not None:
        raise VisitConflict('card has already departed')

    session = get_open_session(connection, view.session_id)
    edition = get_edition(connection, view.commitment.edition_id)
    validate_public_step(edition, session, previous.position, target)

    commitment = view.commitment.stops
    cursor = advance_stop_cursor(commitment.stops, previous.stop_cursor, target)
    progress = VisitProgress(card_id, target, previous.seq + 1, cursor)
    departed = check_departure_ready(progress, commitment.exit, len(commitment.stops))
    if target == commitment.exit and not departed:
        raise VisitConflict('exit reached with mandatory stops still outstanding')
    next_node = None if departed else get_public_next(edition, session, target)

    append_step(connection, VisitStep(card_id, progress.seq, previous.position, target, cursor))
    store_progress(connection, progress)
    if departed:
        record_departure(connection, progress)
    return VisitResult(card_id, target, progress.seq, commitment.stops[:cursor], next_node, departed)
