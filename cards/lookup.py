from dataclasses import dataclass

from cards.print_view import PaperCardView, decode_card_view, encode_card_view


CARD_SCHEMA = '''
CREATE TABLE IF NOT EXISTS paper_cards (
    number INTEGER PRIMARY KEY,
    card_id TEXT NOT NULL UNIQUE,
    request_id TEXT NOT NULL UNIQUE,
    session_id INTEGER NOT NULL REFERENCES open_sessions(session_id),
    snapshot TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS paper_cards_by_session ON paper_cards (session_id, number);
'''


@dataclass(frozen=True)
class CardRecord:
    number: int
    view: PaperCardView


def _card_record(row):
    if row is None:
        return None
    return CardRecord(row['number'], decode_card_view(row['snapshot']))


def store_card(connection, record):
    view = record.view
    connection.execute(
        '''INSERT INTO paper_cards (number, card_id, request_id, session_id, snapshot)
           VALUES (?, ?, ?, ?, ?)''',
        (record.number, view.card_id, view.request_id, view.session_id, encode_card_view(view)),
    )


def find_by_request(connection, request_id):
    return _card_record(connection.execute(
        'SELECT number, snapshot FROM paper_cards WHERE request_id = ?', (request_id,),
    ).fetchone())


def find_card(connection, card_id):
    return _card_record(connection.execute(
        'SELECT number, snapshot FROM paper_cards WHERE card_id = ?', (card_id,),
    ).fetchone())


def list_session_cards(connection, session_id):
    rows = connection.execute(
        'SELECT number, snapshot FROM paper_cards WHERE session_id = ? ORDER BY number',
        (session_id,),
    )
    return tuple(_card_record(row) for row in rows)
