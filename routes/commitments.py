import json
from dataclasses import dataclass

from routes.sign_orders import SignOrder
from routes.stops import RouteStops


ROUTE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS route_commitments (
    route_id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL REFERENCES layout_editions(edition_id),
    snapshot TEXT NOT NULL
);
'''


class RouteNotFound(LookupError):
    pass


@dataclass(frozen=True)
class RouteCommitment:
    route_id: int
    edition_id: int
    stops: RouteStops
    path: tuple[str, ...]
    sign_order: SignOrder

    def to_payload(self):
        return {
            'route_id': self.route_id,
            'edition_id': self.edition_id,
            'entry': self.stops.entry,
            'stops': list(self.stops.stops),
            'exit': self.stops.exit,
            'path': list(self.path),
            'steps': len(self.path) - 1,
            'sign_order': self.sign_order.to_payload(),
        }

    @classmethod
    def from_payload(cls, payload):
        return cls(
            payload['route_id'], payload['edition_id'],
            RouteStops(payload['entry'], tuple(payload['stops']), payload['exit']),
            tuple(payload['path']), SignOrder.from_payload(payload['sign_order']),
        )


def save_route_commitment(connection, edition_id, stops, path, sign_order):
    snapshot = {
        'entry': stops.entry, 'stops': list(stops.stops), 'exit': stops.exit,
        'path': list(path), 'sign_order': sign_order.to_payload(),
    }
    inserted = connection.execute(
        'INSERT INTO route_commitments (edition_id, snapshot) VALUES (?, ?)',
        (edition_id, json.dumps(snapshot, ensure_ascii=False)),
    )
    return RouteCommitment(inserted.lastrowid, edition_id, stops, path, sign_order)


def get_route_commitment(connection, route_id):
    row = connection.execute(
        'SELECT edition_id, snapshot FROM route_commitments WHERE route_id = ?', (route_id,),
    ).fetchone()
    if row is None:
        raise RouteNotFound(f'unknown route: {route_id}')
    payload = json.loads(row['snapshot'])
    payload.update(route_id=route_id, edition_id=row['edition_id'])
    return RouteCommitment.from_payload(payload)
