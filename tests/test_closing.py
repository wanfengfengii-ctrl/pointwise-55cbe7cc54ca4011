from contextlib import closing

from cards.issuance import issue_card
from closing.freeze import close_gallery
from tests.support import GalleryTestCase, NORMAL_WALK, load_sample, running_process


class TestClosing(GalleryTestCase):
    def test_incomplete_card(self):
        session = self.open_normal()
        card = self.issue(session, 'still-walking')
        for node in ('J', 'A', 'T'):
            result = self.step(card, node)
        self.assertEqual(result['visited_stops'], ['T'])
        self.assertEqual(self.close_session(session, 409)['pending_cards'], [card['card_id']])
        self.get('/reports/R000001', 404)
        self.step(card, 'C')
        self.step(card, 'X')
        self.assertEqual(self.close_session(session)['cards'][0]['walk'], list(NORMAL_WALK))

    def test_unstarted_card(self):
        session = self.open_normal()
        first = self.issue(session, 'completed')
        second = self.issue(session, 'has-not-started')
        self.walk_normal(first)
        self.assertEqual(self.close_session(session, 409)['pending_cards'], [second['card_id']])
        self.walk_normal(second)
        report = self.close_session(session)
        self.assertEqual([item['card'] for item in report['cards']], [first, second])
        self.assertEqual([item['walk'] for item in report['cards']], [list(NORMAL_WALK), list(NORMAL_WALK)])

    def test_issue_close_race(self):
        first_session = self.open_normal()
        with closing(self.api.connection()) as pending_close:
            with self.database.write() as transaction:
                card = issue_card(transaction, first_session, 'issue-wins').to_payload()
                self.api.send_post(pending_close, '/close', {'session_id': first_session})
            status, result = self.api.receive(pending_close)
        self.assertEqual(status, 409, result)
        self.assertEqual(result['pending_cards'], [card['card_id']])
        self.walk_normal(card)
        self.assertEqual(self.close_session(first_session)['cards'][0]['card'], card)

        second_session = self.open_normal()
        prior = self.issue(second_session, 'already-walked')
        self.walk_normal(prior)
        with closing(self.api.connection()) as pending_issue:
            with self.database.write() as transaction:
                frozen = close_gallery(transaction, second_session).to_payload()
                self.api.send_post(pending_issue, '/cards/issue', {
                    'session_id': second_session, 'request_id': 'close-wins',
                })
            status, result = self.api.receive(pending_issue)
        self.assertEqual(status, 409, result)
        self.assertEqual([item['card'] for item in frozen['cards']], [prior])
        self.assertEqual(self.get('/reports/' + frozen['report_id']), frozen)
        self.assertEqual(self.issue(second_session, 'already-walked'), prior)
        with self.database.read() as connection:
            self.assertIsNone(connection.execute(
                'SELECT card_id FROM paper_cards WHERE request_id = ?', ('close-wins',),
            ).fetchone())

    def test_frozen_report(self):
        session = self.open_normal()
        card = self.issue(session, 'report-original')
        self.walk_normal(card)
        report = self.close_session(session)
        self.assertEqual(report['session_id'], session)
        self.assertEqual(report['cards'][0]['card'], card)
        self.assertEqual(report['cards'][0]['walk'], list(NORMAL_WALK))
        self.assertEqual(report['cards'][0]['visited_stops'], ['T', 'C'])
        self.assertEqual(report['cards'][0]['departure']['position'], 'X')
        self.stop_server()
        with running_process(self.db_path) as restarted:
            self.assertEqual(self.get('/reports/' + report['report_id'], client=restarted), report)
            self.assertEqual(self.close_session(session, client=restarted), report)

    def test_later_session(self):
        first_session = self.open_normal()
        first = self.issue(first_session, 'original-card')
        self.walk_normal(first)
        old_report = self.close_session(first_session)
        self.stop_server()
        with running_process(self.db_path) as restarted:
            self.assertEqual(self.get('/reports/' + old_report['report_id'], client=restarted), old_report)
            fork = load_sample('forks.json')['single']
            plan = self.prepare(fork['layout'], fork['talk_route'], restarted)
            self.assertEqual(plan['path'], ['S', 'J', 'B', 'X'])
            later_session = self.open_route(plan, restarted)
            later = self.issue(later_session, 'later-card', client=restarted)
            for node in ('J', 'B', 'X'):
                self.step(later, node, client=restarted)
            later_report = self.close_session(later_session, client=restarted)
            self.assertNotEqual(later_report['report_id'], old_report['report_id'])
            self.assertEqual(later_report['cards'][0]['walk'], ['S', 'J', 'B', 'X'])
            self.assertEqual(self.get('/reports/' + old_report['report_id'], client=restarted), old_report)

    def test_reinitialize(self):
        session = self.open_normal()
        original = self.issue(session, 'kept-card')
        self.walk_normal(original)
        report = self.close_session(session)
        sample = load_sample('forks.json')['dual']
        custom = self.request('/layouts/freeze', sample['layout'])
        route_args = dict(sample['talk_route'], edition_id=custom['edition_id'])
        self.stop_server()
        with running_process(self.db_path) as restarted:
            route = self.request('/routes', route_args, client=restarted)
            self.assertEqual(route['edition_id'], custom['edition_id'])
            self.assertEqual(route['path'], ['S', 'K', 'B', 'X'])
            self.assertEqual(self.issue(session, 'kept-card', client=restarted), original)
            self.assertEqual(self.get('/reports/' + report['report_id'], client=restarted), report)
            new_session = self.open_route(route, restarted)
            new_card = self.issue(new_session, 'after-initialize', client=restarted)
            self.assertEqual(new_card['card_id'], 'C000002')

    def test_unknown_report(self):
        self.get('/reports/R999999', 404)
