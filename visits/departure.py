from dataclasses import dataclass

from visits.journal import VisitProgress


DEPARTURE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS visit_departures (
    card_id TEXT PRIMARY KEY REFERENCES paper_cards(card_id),
    position TEXT NOT NULL,
    seq INTEGER NOT NULL CHECK (seq >= 0)
);
'''


@dataclass(frozen=True)
class Departure:
    card_id: str
    position: str
    seq: int


def check_departure_ready(progress: VisitProgress, exit_node, stop_count):
    return progress.position == exit_node and progress.stop_cursor == stop_count


def record_departure(connection, progress):
    departure = Departure(progress.card_id, progress.position, progress.seq)
    connection.execute(
        'INSERT INTO visit_departures (card_id, position, seq) VALUES (?, ?, ?)',
        (departure.card_id, departure.position, departure.seq),
    )
    return departure


def get_departure(connection, card_id):
    row = connection.execute(
        'SELECT card_id, position, seq FROM visit_departures WHERE card_id = ?', (card_id,),
    ).fetchone()
    if row is None:
        return None
    return Departure(**dict(row))


def list_session_departures(connection, session_id):
    rows = connection.execute(
        '''SELECT d.card_id, d.position, d.seq FROM paper_cards AS c
           JOIN visit_departures AS d ON d.card_id = c.card_id
           WHERE c.session_id = ? ORDER BY c.number''',
        (session_id,),
    )
    return tuple(Departure(**dict(row)) for row in rows)
