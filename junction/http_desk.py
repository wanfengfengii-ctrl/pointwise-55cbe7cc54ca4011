"""A junction desk that can serve a trial turnout while the gallery is stopped.

The desk shares the venue database with the gallery service.  Staff hand over the
originals each desk prints; the desk only records preparation, starts, flips and
abandonments and never fills in the gallery's arrival report itself.
"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from junction.records import (
    DEFAULT_POLICY,
    POLICIES,
    JunctionConflict,
    JunctionPending,
    UnknownTicket,
    establish_policy,
)
from junction.service import (
    abandon_ticket,
    flip_turnout,
    install_turnout,
    prepare_ticket,
    read_start,
    start_ticket,
)
from routes.http_service import initialize_database
from routes.opening import SessionNotFound
from visits.admission import UnknownCard


_POST_PATHS = ('/junction/install', '/junction/prepare', '/junction/start',
               '/junction/abandon', '/junction/flip')
_CONFLICT = (JunctionConflict,)
_PENDING = (JunctionPending,)
_NOT_FOUND = (UnknownTicket, SessionNotFound, UnknownCard)


def _dispatch(connection, path, payload):
    if path == '/junction/install':
        return install_turnout(connection, payload)
    if path == '/junction/prepare':
        return prepare_ticket(connection, payload)
    if path == '/junction/start':
        return start_ticket(connection, payload)
    if path == '/junction/abandon':
        return abandon_ticket(connection, payload)
    return flip_turnout(connection, payload)


class DeskRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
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
                result = _dispatch(connection, path, payload)
        except _PENDING as error:
            self._reply(202, error.payload)
        except _CONFLICT as error:
            self._reply(409, {'error': str(error)})
        except _NOT_FOUND as error:
            self._reply(404, {'error': str(error)})
        except ValueError as error:
            self._reply(400, {'error': str(error)})
        else:
            self._reply(200, result)

    def do_GET(self):
        path, _, query = self.path.partition('?')
        if path == '/health':
            self._reply(200, {'ready': True})
            return
        if path != '/junction/start':
            self._reply(404, {'error': 'unknown endpoint'})
            return
        try:
            values = parse_qs(query).get('start_id')
            if not values:
                raise ValueError('a start_id query parameter is required')
            with self.server.database.read() as connection:
                payload, status = read_start(connection, values[0])
        except _PENDING as error:
            self._reply(202, error.payload)
        except _CONFLICT as error:
            self._reply(409, {'error': str(error)})
        except _NOT_FOUND as error:
            self._reply(404, {'error': str(error)})
        except ValueError as error:
            self._reply(400, {'error': str(error)})
        else:
            self._reply(status, payload)


def make_server(path, port=0, *, host='127.0.0.1', policy=None):
    if host != '127.0.0.1':
        raise ValueError('junction desk must use 127.0.0.1')
    # The two desks are one trusted environment: share the gallery's schema.
    database = initialize_database(path)
    with database.write() as connection:
        establish_policy(connection, policy or DEFAULT_POLICY)
    server = ThreadingHTTPServer((host, port), DeskRequestHandler)
    server.database = database
    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description='榕桥社区展馆岔口台')
    parser.add_argument('--db', required=True)
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--policy', choices=POLICIES, default=None)
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error('--port must be between 0 and 65535')
    with make_server(args.db, args.port, host=args.host, policy=args.policy) as server:
        host, port = server.server_address
        print(json.dumps({'host': host, 'port': port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
