import json
from dataclasses import dataclass

from junction.records import TurnoutDetail, store_issue
from junction.turnout import TurnoutConflict, parse_turnout, validate_turnout
from layout.editions import get_edition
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


@dataclass(frozen=True)
class OpenResult:
    session: OpenSession
    turnout: TurnoutDetail | None = None

    def to_payload(self):
        payload = self.session.to_payload()
        if self.turnout is not None:
            payload['turnout'] = self.turnout.to_payload()
        return payload


def open_gallery(connection, route_id, installed, turnout=None):
    commitment = get_route_commitment(connection, route_id)
    try:
        accepted = compare_installed_signs(commitment.sign_order, installed)
    except SignOrderConflict as error:
        raise OpeningConflict(str(error)) from error

    request = detail = None
    if turnout is not None:
        request = parse_turnout(turnout)
        edition = get_edition(connection, commitment.edition_id)
        rehearsal = OpenSession(0, route_id, accepted)
        try:
            junction, initial, _, _ = validate_turnout(edition, rehearsal, commitment, request)
        except TurnoutConflict as error:
            raise OpeningConflict(str(error)) from error

    inserted = connection.execute(
        'INSERT INTO open_sessions (route_id, installed_signs) VALUES (?, ?)',
        (route_id, json.dumps(accepted.to_payload(), ensure_ascii=False)),
    )
    session = OpenSession(inserted.lastrowid, route_id, accepted)
    if request is None:
        return OpenResult(session)
    detail = TurnoutDetail(session.session_id, request.sign_id, junction, initial,
                           request.alternate, request.merge)
    store_issue(connection, detail)
    return OpenResult(session, detail)


def get_open_session(connection, session_id):
    row = connection.execute(
        'SELECT route_id, installed_signs FROM open_sessions WHERE session_id = ?', (session_id,),
    ).fetchone()
    if row is None:
        raise SessionNotFound(f'unknown open session: {session_id}')
    signs = SignOrder.from_payload(json.loads(row['installed_signs']))
    return OpenSession(session_id, row['route_id'], signs)
