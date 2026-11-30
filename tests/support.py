import http.client
import json
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing, contextmanager
from pathlib import Path

from routes.http_service import make_server


ROOT = Path(__file__).resolve().parents[1]
NORMAL_WALK = ('S', 'J', 'A', 'T', 'C', 'X')
NORMAL_SIGNS = [{'sign_id': 'J-public', 'next': 'A'}]


def load_sample(name='gallery.json'):
    return json.loads((ROOT / 'samples' / name).read_text(encoding='utf-8'))


def passage(source, target, opened=True):
    return {'id': f'{source}-{target}', 'source': source, 'target': target, 'open': opened}


class GalleryClient:
    def __init__(self, host, port):
        self.host = host
        self.port = port

    def connection(self):
        return http.client.HTTPConnection(self.host, self.port, timeout=12)

    def send_post(self, connection, path, payload):
        connection.request('POST', path, json.dumps(payload).encode('utf-8'),
                           {'Content-Type': 'application/json'})

    def receive(self, connection):
        with connection.getresponse() as response:
            return response.status, json.loads(response.read().decode('utf-8'))

    def post(self, path, payload):
        with closing(self.connection()) as connection:
            self.send_post(connection, path, payload)
            return self.receive(connection)

    def get(self, path):
        with closing(self.connection()) as connection:
            connection.request('GET', path)
            return self.receive(connection)


@contextmanager
def running_process(db_path):
    command = [sys.executable, '-B', '-m', 'routes.http_service', '--db', str(db_path), '--port', '0']
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, text=True, encoding='utf-8')
    ready = queue.Queue()
    try:
        reader = threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            line = ready.get(timeout=12)
        except queue.Empty as error:
            raise RuntimeError('gallery process did not announce its address') from error
        if not line:
            raise RuntimeError('gallery process exited before announcing its address')
        yield GalleryClient(**json.loads(line))
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()


class GalleryTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='gallery-test-')
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / 'gallery.sqlite3'
        self.server = make_server(self.db_path)
        self.database = self.server.database
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True,
        )
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.api = GalleryClient(*self.server.server_address)

    def stop_server(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)
            self.assertFalse(self.thread.is_alive())
            self.server = None

    def request(self, path, payload, status=200, client=None):
        result, body = (client or self.api).post(path, payload)
        self.assertEqual(result, status, body)
        return body

    def get(self, path, status=200, client=None):
        result, body = (client or self.api).get(path)
        self.assertEqual(result, status, body)
        return body

    def prepare(self, layout=None, route=None, client=None):
        sample = load_sample()
        if layout is None:
            layout = sample['layout']
        if route is None:
            route = sample['route']
        edition = self.request('/layouts/freeze', layout, client=client)
        return self.request('/routes', dict(route, edition_id=edition['edition_id']), client=client)

    def open_route(self, route, client=None):
        payload = {'route_id': route['route_id'], 'installed_signs': route['sign_order']}
        return self.request('/open', payload, client=client)['session_id']

    def open_normal(self, client=None):
        return self.open_route(self.prepare(client=client), client=client)

    def issue(self, session_id, request_id, status=200, client=None):
        payload = {'session_id': session_id, 'request_id': request_id}
        return self.request('/cards/issue', payload, status, client)

    def step(self, card, target, status=200, client=None):
        return self.request('/visits/step', {'card_id': card['card_id'], 'next': target}, status, client)

    def walk_normal(self, card, client=None):
        return [self.step(card, target, client=client) for target in NORMAL_WALK[1:]]

    def close_session(self, session_id, status=200, client=None):
        return self.request('/close', {'session_id': session_id}, status, client)
