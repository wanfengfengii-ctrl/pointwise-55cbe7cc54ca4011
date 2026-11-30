from dataclasses import dataclass

from cards.lookup import list_session_cards
from cards.print_view import PaperCardView
from routes.stops import advance_stop_cursor
from visits.admission import project_entry
from visits.departure import Departure, check_departure_ready, list_session_departures
from visits.journal import VisitProgress, VisitStep, read_progress, read_steps


@dataclass(frozen=True)
class ReconciledCard:
    original: PaperCardView
    progress: VisitProgress
    steps: tuple[VisitStep, ...]
    departure: Departure | None

    def complete(self):
        if self.departure is None:
            return False
        commitment = self.original.commitment.stops
        entry = project_entry(self.original)
        position, cursor = entry.position, entry.stop_cursor
        for seq, step in enumerate(self.steps, 1):
            if step.source != position or step.seq != seq:
                return False
            position = step.target
            cursor = advance_stop_cursor(commitment.stops, cursor, position)
            if step.stop_cursor != cursor:
                return False
        final = VisitProgress(self.original.card_id, position, len(self.steps), cursor)
        return (final == self.progress
                and self.departure == Departure(final.card_id, final.position, final.seq)
                and check_departure_ready(final, commitment.exit, len(commitment.stops)))


def reconcile_session(connection, session_id):
    cards = list_session_cards(connection, session_id)
    departures = {item.card_id: item for item in list_session_departures(connection, session_id)}
    reconciled = []
    for record in cards:
        view = record.view
        progress = read_progress(connection, view.card_id)
        if progress is None:
            progress = project_entry(view)
        reconciled.append(ReconciledCard(
            view, progress, read_steps(connection, view.card_id), departures.get(view.card_id),
        ))
    return tuple(reconciled)
