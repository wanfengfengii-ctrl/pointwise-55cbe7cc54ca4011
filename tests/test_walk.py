from tests.support import GalleryTestCase, NORMAL_WALK, running_process
from visits.departure import get_departure, list_session_departures
from visits.journal import read_progress, read_steps


class TestWalk(GalleryTestCase):
    def test_reissue(self):
        session = self.open_normal()
        original = self.issue(session, 'visitor-1')
        self.assertEqual(self.issue(session, 'visitor-1'), original)
        self.assertIn(original['card_id'], original['body'])
        self.assertEqual(original['commitment']['path'], list(NORMAL_WALK))
        self.assertEqual(self.close_session(session, 409)['pending_cards'], [original['card_id']])

    def test_request_conflict(self):
        first = self.open_normal()
        original = self.issue(first, 'same-request')
        second = self.open_normal()
        self.issue(second, 'same-request', 409)
        self.request('/cards/issue', {'session_id': first, 'request_id': 'same-request',
                                     'batch': 'other'}, 409)
        self.assertEqual(self.issue(first, 'same-request'), original)
        self.assertEqual(self.close_session(second)['cards'], [])

    def test_closed_reissue(self):
        session = self.open_normal()
        original = self.issue(session, 'printed')
        self.walk_normal(original)
        report = self.close_session(session)
        self.stop_server()
        with running_process(self.db_path) as restarted:
            self.assertEqual(self.issue(session, 'printed', client=restarted), original)
            self.issue(session, 'fresh-after-close', 409, restarted)
            self.assertEqual(self.close_session(session, client=restarted), report)

    def test_complete(self):
        session = self.open_normal()
        card = self.issue(session, 'full-walk')
        results = self.walk_normal(card)
        self.assertEqual([reply['position'] for reply in results], ['J', 'A', 'T', 'C', 'X'])
        self.assertEqual([reply['next'] for reply in results], ['A', 'T', 'C', 'X', None])
        self.assertEqual([reply['visited_stops'] for reply in results], [[], [], ['T'], ['T', 'C'], ['T', 'C']])
        self.assertEqual([reply['seq'] for reply in results], [1, 2, 3, 4, 5])
        self.assertEqual([reply['departed'] for reply in results], [False, False, False, False, True])
        record = self.close_session(session)['cards'][0]
        self.assertEqual(record['departure'], {'card_id': card['card_id'], 'position': 'X', 'seq': 5})
        self.assertEqual(record['walk'], list(NORMAL_WALK))

    def test_stop_cursor(self):
        route = self.prepare(route={'entry': 'S', 'stops': ['S', 'S', 'T', 'T', 'C'], 'exit': 'X'})
        self.assertEqual(route['path'], list(NORMAL_WALK))
        session = self.open_route(route)
        card = self.issue(session, 'repeated-stops')
        results = self.walk_normal(card)
        self.assertEqual([reply['visited_stops'] for reply in results], [
            ['S', 'S'], ['S', 'S'], ['S', 'S', 'T', 'T'],
            ['S', 'S', 'T', 'T', 'C'], ['S', 'S', 'T', 'T', 'C'],
        ])
        record = self.close_session(session)['cards'][0]
        self.assertEqual([step['target'] for step in record['steps']], ['J', 'A', 'T', 'C', 'X'])
        self.assertEqual([step['stop_cursor'] for step in record['steps']], [2, 2, 4, 5, 5])

    def test_exit_only(self):
        session = self.open_normal()
        card = self.issue(session, 'exit-required')
        for node in ('J', 'A', 'T', 'C'):
            latest = self.step(card, node)
        self.assertEqual(latest['visited_stops'], ['T', 'C'])
        self.assertFalse(latest['departed'])
        self.assertEqual(latest['next'], 'X')
        with self.database.read() as connection:
            self.assertIsNone(get_departure(connection, card['card_id']))
        self.assertEqual(self.close_session(session, 409)['pending_cards'], [card['card_id']])
        self.assertTrue(self.step(card, 'X')['departed'])
        self.step(card, 'X', 409)
        with self.database.read() as connection:
            departures = list_session_departures(connection, session)
        self.assertEqual([(item.card_id, item.position, item.seq) for item in departures],
                         [(card['card_id'], 'X', 5)])

    def test_zero_step(self):
        layout = {'nodes': ['S'], 'passages': [], 'sign_positions': []}
        route = self.prepare(layout, {'entry': 'S', 'stops': ['S', 'S'], 'exit': 'S'})
        self.assertEqual(route['steps'], 0)
        self.assertEqual(route['path'], ['S'])
        session = self.open_route(route)
        card = self.issue(session, 'zero-card')
        self.assertEqual(self.issue(session, 'zero-card'), card)
        self.step(card, 'S', 409)
        report = self.close_session(session)
        self.assertEqual(len(report['cards']), 1)
        record = report['cards'][0]
        self.assertEqual(record['walk'], ['S'])
        self.assertEqual(record['steps'], [])
        self.assertEqual(record['visited_stops'], ['S', 'S'])
        self.assertEqual(record['departure'], {'card_id': card['card_id'], 'position': 'S', 'seq': 0})
        with self.database.read() as connection:
            self.assertEqual(len(list_session_departures(connection, session)), 1)

    def test_wrong_turn(self):
        card = self.issue(self.open_normal(), 'wrong-way')
        self.assertEqual(self.step(card, 'J')['next'], 'A')
        self.step(card, 'B', 409)
        recovered = self.step(card, 'A')
        self.assertEqual((recovered['position'], recovered['next'], recovered['seq']), ('A', 'T', 2))

    def test_rollback(self):
        session = self.open_normal()
        card = self.issue(session, 'rollback')
        self.step(card, 'J')
        with self.database.read() as connection:
            initial_progress = read_progress(connection, card['card_id'])
            initial_steps = read_steps(connection, card['card_id'])
        self.step(card, 'B', 409)
        with self.database.read() as connection:
            self.assertEqual(read_progress(connection, card['card_id']), initial_progress)
            self.assertEqual(read_steps(connection, card['card_id']), initial_steps)
            self.assertIsNone(get_departure(connection, card['card_id']))
        for node in ('A', 'T', 'C', 'X'):
            self.step(card, node)
        actual = self.close_session(session)['cards'][0]
        self.assertEqual(actual['walk'], list(NORMAL_WALK))
        self.assertEqual([step['seq'] for step in actual['steps']], [1, 2, 3, 4, 5])

    def test_unknown_card(self):
        self.request('/visits/step', {'card_id': 'never-issued', 'next': 'S'}, 404)
