"""Exercise a trial turnout across two independent desks and two processes."""
import tempfile
from pathlib import Path

from tests.local_services import running_api
from tests.support import GalleryTestCase, load_sample

TURNOUT = {'sign_id': 'J-public', 'alternate': 'B', 'merge': 'T'}

running_desk = lambda database: running_api('junction.http_desk', database)


class TestTurnoutAcrossProcesses(GalleryTestCase):
    def test_desk_survives_gallery_stop(self):
        self.stop_server()
        with tempfile.TemporaryDirectory(prefix='turnout-') as directory:
            database = Path(directory) / 'gallery.sqlite3'
            with running_api('routes.http_service', database) as gallery:
                sample = load_sample()
                edition = gallery.post('/layouts/freeze', sample['layout'])[1]
                route = gallery.post('/routes', dict(
                    sample['route'], edition_id=edition['edition_id']))[1]
                opened = gallery.post('/open', {
                    'route_id': route['route_id'], 'installed_signs': route['sign_order'],
                    'turnout': TURNOUT,
                })[1]
                session = opened['session_id']
                first = gallery.post('/cards/issue', {
                    'session_id': session, 'request_id': 'jia'})[1]
                second = gallery.post('/cards/issue', {
                    'session_id': session, 'request_id': 'yi'})[1]
                first_visit = gallery.post('/visits/step', {
                    'card_id': first['card_id'], 'next': 'J'})[1]['junction_visit']
                second_visit = gallery.post('/visits/step', {
                    'card_id': second['card_id'], 'next': 'J'})[1]['junction_visit']
                gallery_turnout = opened['turnout']

            # The gallery's own process is stopped; only the desks remain.
            with running_desk(database) as desk:
                reply = desk.post('/junction/install', {'turnout': gallery_turnout})
                self.assertEqual(reply[0], 200, reply[1])
                self.assertEqual(reply[1]['turnout'], gallery_turnout)
                policy = reply[1]['policy']
                self.assertIn(policy, ('honor_preparation', 'expire_preparation'))

                self.assertEqual(desk.post('/junction/prepare', {
                    'ticket_id': 'A-ticket', 'junction_visit': first_visit})[1]['next'], 'A')
                start = desk.post('/junction/start', {
                    'ticket_id': 'A-ticket', 'next': 'A'})[1]
                self.assertEqual(start, {'start_id': 'A-ticket',
                                         'junction_visit': first_visit, 'next': 'A'})
                self.assertEqual(desk.get('/junction/start?start_id=A-ticket'),
                                 (200, start))

                if policy == 'honor_preparation':
                    # A second visitor holds an unused old-direction preparation.
                    self.assertEqual(desk.post('/junction/prepare', {
                        'ticket_id': 'held-ticket', 'junction_visit': second_visit})[1]['next'],
                        'A')
                    status, held = desk.post('/junction/flip', {
                        'session_id': session, 'request_id': 'flip'})
                    self.assertEqual(status, 202, held)
                    self.assertEqual(held.get('pending_tickets'), ['held-ticket'])
                    desk.post('/junction/abandon', {'ticket_id': 'held-ticket'})
                    status, flipped = desk.post('/junction/flip', {
                        'session_id': session, 'request_id': 'flip'})
                    self.assertEqual((status, flipped['next']), (200, 'B'))
                    self.assertEqual(desk.get('/junction/start?start_id=held-ticket')[0], 409)
                else:
                    # The flip retires the unused old-direction preparation.
                    self.assertEqual(desk.post('/junction/prepare', {
                        'ticket_id': 'held-ticket', 'junction_visit': second_visit})[1]['next'],
                        'A')
                    status, flipped = desk.post('/junction/flip', {
                        'session_id': session, 'request_id': 'flip'})
                    self.assertEqual((status, flipped['next']), (200, 'B'))
                    self.assertEqual(desk.get('/junction/start?start_id=held-ticket')[0], 409)
                    status, refused = desk.post('/junction/start', {
                        'ticket_id': 'held-ticket', 'next': 'A'})
                    self.assertEqual(status, 409, refused)

                self.assertEqual(desk.post('/junction/prepare', {
                    'ticket_id': 'B-ticket', 'junction_visit': second_visit})[1]['next'], 'B')
                desk.post('/junction/start', {'ticket_id': 'B-ticket', 'next': 'B'})

            with running_api('routes.http_service', database) as gallery:
                reply_b = gallery.post('/visits/step', {
                    'card_id': second['card_id'], 'next': 'B', 'start_id': 'B-ticket'})
                self.assertEqual(reply_b[0], 200, reply_b[1])
                reply_a = gallery.post('/visits/step', {
                    'card_id': first['card_id'], 'next': 'A', 'start_id': 'A-ticket'})
                self.assertEqual(reply_a[0], 200, reply_a[1])
                self.assertEqual(reply_a[1]['seq'], 2)
                for card in (first, second):
                    for node in ('T', 'C', 'X'):
                        status, body = gallery.post('/visits/step', {
                            'card_id': card['card_id'], 'next': node})
                        self.assertEqual(status, 200, body)
                closed = gallery.post('/close', {'session_id': session})
                self.assertEqual(closed[0], 200, closed[1])
                walks = {item['card']['card_id']: item['walk']
                         for item in closed[1]['cards']}
                self.assertEqual(walks[first['card_id']], ['S', 'J', 'A', 'T', 'C', 'X'])
                self.assertEqual(walks[second['card_id']], ['S', 'J', 'B', 'T', 'C', 'X'])
