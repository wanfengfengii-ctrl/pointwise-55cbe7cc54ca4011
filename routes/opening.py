import json
from dataclasses import dataclass

from routes.commitments import get_route_commitment
from routes.sign_orders import SignOrder, SignOrderConflict, compare_installed_signs


OPENING_SCHEMA = '''
CREATE TABLE IF NOT EXISTS open_sessions (
    session_id INTEGER PRIMARY KEY,
    route_id INTEGER NOT NULL REFERENCES route_commitments(route_id),
    installed_signs TEXT NOT NULL
);
'''


class OpeningConflict(RuntimeError):
    pass


class SessionNotFound(LookupError):
    pass


@dataclass(frozen=True)
class OpenSession:
    session_id: int
    route_id: int
    installed_signs: SignOrder

    def to_payload(self):
        return {
            'session_id': self.session_id,
            'route_id': self.route_id,
            'installed_signs': self.installed_signs.to_payload(),
        }


def open_gallery(connection, route_id, installed):
    commitment = get_route_commitment(connection, route_id)
    try:
        accepted = compare_installed_signs(commitment.sign_order, installed)
    except SignOrderConflict as error:
        raise OpeningConflict(str(error)) from error
    inserted = connection.execute(
        'INSERT INTO open_sessions (route_id, installed_signs) VALUES (?, ?)',
        (route_id, json.dumps(accepted.to_payload(), ensure_ascii=False)),
    )
    return OpenSession(inserted.lastrowid, route_id, accepted)


def get_open_session(connection, session_id):
    row = connection.execute(
        'SELECT route_id, installed_signs FROM open_sessions WHERE session_id = ?', (session_id,),
    ).fetchone()
    if row is None:
        raise SessionNotFound(f'unknown open session: {session_id}')
    signs = SignOrder.from_payload(json.loads(row['installed_signs']))
    return OpenSession(session_id, row['route_id'], signs)
