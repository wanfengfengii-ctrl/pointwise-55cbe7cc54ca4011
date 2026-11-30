import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cards.issuance import CardIssueConflict, issue_card
from cards.lookup import CARD_SCHEMA
from cards.numbering import CARD_COUNTER_SCHEMA
from closing.eligibility import CloseBlocked
from closing.freeze import close_gallery
from closing.history import REPORT_SCHEMA, ReportNotFound, read_report
from closing.transactions import GalleryDatabase
from layout.editions import LAYOUT_SCHEMA, EditionNotFound, freeze_layout
from layout.nodes import require_node_id
from routes.commitments import ROUTE_SCHEMA, RouteNotFound
from routes.opening import OPENING_SCHEMA, OpeningConflict, SessionNotFound, open_gallery
from routes.planning import RouteConflict, plan_route
from visits.admission import UnknownCard
from visits.departure import DEPARTURE_SCHEMA
from visits.guidance import WrongTurn
from visits.journal import VISIT_SCHEMA
from visits.movement import VisitConflict, advance_visit


_NOT_FOUND = (EditionNotFound, RouteNotFound, SessionNotFound, UnknownCard, ReportNotFound)
_CONFLICT = (RouteConflict, OpeningConflict, CardIssueConflict, WrongTurn, VisitConflict)
_POST_PATHS = {'/layouts/freeze', '/routes', '/open', '/cards/issue', '/visits/step', '/close'}


def initialize_database(path):
    database = GalleryDatabase(path)
    database.initialize((
        LAYOUT_SCHEMA, ROUTE_SCHEMA, OPENING_SCHEMA, CARD_COUNTER_SCHEMA, CARD_SCHEMA,
        VISIT_SCHEMA, DEPARTURE_SCHEMA, REPORT_SCHEMA,
    ))
    return database


def _number(payload, name):
    value = payload.get(name)
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise ValueError(f'{name} must be a positive integer identifier')
    return value


def _dispatch_post(connection, path, payload):
    if path == '/layouts/freeze':
        return freeze_layout(connection, payload)
    if path == '/routes':
        return plan_route(connection, _number(payload, 'edition_id'), payload)
    if path == '/open':
        return open_gallery(connection, _number(payload, 'route_id'), payload.get('installed_signs'))
    if path == '/cards/issue':
        return issue_card(
            connection, _number(payload, 'session_id'),
            require_node_id(payload.get('request_id'), 'request_id'),
            require_node_id(payload.get('batch', 'default'), 'batch'),
        )
    if path == '/visits/step':
        return advance_visit(
            connection, require_node_id(payload.get('card_id'), 'card_id'),
            require_node_id(payload.get('next'), 'next'),
        )
    return close_gallery(connection, _number(payload, 'session_id'))


class GalleryRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # The command's stdout carries its listening address for local clients.
        return

    def _reply(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_object(self):
        length = int(self.headers.get('Content-Length', '0'))
        if length <= 0:
            raise ValueError('a JSON request object is required')
        payload = json.loads(self.rfile.read(length).decode('utf-8'))
        if not isinstance(payload, dict):
            raise ValueError('request JSON must be an object')
        return payload

    def do_POST(self):
        path = self.path.partition('?')[0]
        if path not in _POST_PATHS:
            self._reply(404, {'error': 'unknown endpoint'})
            return
        try:
            payload = self._read_object()
            with self.server.database.write() as connection:
                result = _dispatch_post(connection, path, payload).to_payload()
        except CloseBlocked as error:
            self._reply(409, {'error': str(error), 'pending_cards': list(error.pending_cards)})
        except _CONFLICT as error:
            self._reply(409, {'error': str(error)})
        except _NOT_FOUND as error:
            self._reply(404, {'error': str(error)})
        except ValueError as error:
            self._reply(400, {'error': str(error)})
        else:
            self._reply(200, result)

    def do_GET(self):
        path = self.path.partition('?')[0]
        if path == '/health':
            self._reply(200, {'ready': True})
            return
        parts = path.split('/')
        if len(parts) != 3 or parts[1] != 'reports' or not parts[2]:
            self._reply(404, {'error': 'unknown endpoint'})
            return
        try:
            with self.server.database.read() as connection:
                report = read_report(connection, parts[2]).to_payload()
        except ReportNotFound as error:
            self._reply(404, {'error': str(error)})
        else:
            self._reply(200, report)


def make_server(path, port=0, *, host='127.0.0.1'):
    if host != '127.0.0.1':
        raise ValueError('gallery listener must use 127.0.0.1')
    database = initialize_database(path)
    server = ThreadingHTTPServer((host, port), GalleryRequestHandler)
    server.database = database
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='榕桥社区展馆纸卡导览服务')
    parser.add_argument('--db', required=True)
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error('--port must be between 0 and 65535')
    with make_server(args.db, args.port, host=args.host) as server:
        host, port = server.server_address
        print(json.dumps({'host': host, 'port': port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
