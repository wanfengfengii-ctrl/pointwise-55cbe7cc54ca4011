from junction.records import configure_policy
from tests.support import GalleryTestCase, NORMAL_SIGNS, load_sample

TURNOUT = {'sign_id': 'J-public', 'alternate': 'B', 'merge': 'T'}


class PolicyTestCase(GalleryTestCase):
    POLICY = None

    def setUp(self):
        super().setUp()
        configure_policy(self.POLICY or 'honor_preparation')

    def tearDown(self):
        configure_policy('honor_preparation')
        super().tearDown()

    def morning(self):
        sample = load_sample()
        route = self.prepare(sample['layout'], sample['route'])
        opened = self.request('/open', {
            'route_id': route['route_id'], 'installed_signs': NORMAL_SIGNS, 'turnout': TURNOUT,
        })
        installed = self.request('/junction/install', {'turnout': opened['turnout']})
        return opened, installed

    def prepare_ticket(self, card, ticket_id):
        visit = self.step(card, 'J')['junction_visit']
        prepared = self.request('/junction/prepare', {
            'ticket_id': ticket_id, 'junction_visit': visit})
        return visit, prepared


class TestHonorPreparation(PolicyTestCase):
    POLICY = 'honor_preparation'

    def test_hold_then_resume(self):
        opened, installed = self.morning()
        self.assertEqual(installed['policy'], 'honor_preparation')
        session = opened['session_id']
        jia = self.issue(session, 'jia')
        bing = self.issue(session, 'bing')
        _, prepared = self.prepare_ticket(jia, 'jia-ticket')
        self.assertEqual(prepared['next'], 'A')
        # Bing starts toward A before anyone flips and has not reported yet.
        self.prepare_ticket(bing, 'bing-ticket')
        self.request('/junction/start', {'ticket_id': 'bing-ticket', 'next': 'A'})

        pending = self.request('/junction/flip', {'session_id': session,
                                                  'request_id': 'flip'}, 202)
        self.assertEqual(pending['policy'], 'honor_preparation')
        self.assertEqual(pending['pending_tickets'], ['jia-ticket'])
        # The same request id can resume once the unused preparation is settled.
        self.request('/junction/start', {'ticket_id': 'jia-ticket', 'next': 'A'})
        flipped = self.request('/junction/flip', {'session_id': session,
                                                  'request_id': 'flip'})
        self.assertEqual(flipped['next'], 'B')
        # Both old-direction starts still report, even after the flip.
        for card, ticket_id in ((jia, 'jia-ticket'), (bing, 'bing-ticket')):
            reply = self.request('/visits/step', {
                'card_id': card['card_id'], 'next': 'A', 'start_id': ticket_id})
            self.assertEqual(reply['seq'], 2)
        for card in (jia, bing):
            for node in ('T', 'C', 'X'):
                self.step(card, node)
        report = self.close_session(session)
        self.assertEqual({item['card']['card_id']: item['walk'] for item in report['cards']},
                         {jia['card_id']: ['S', 'J', 'A', 'T', 'C', 'X'],
                          bing['card_id']: ['S', 'J', 'A', 'T', 'C', 'X']})

    def test_honor_policy_keeps_prepared_ticket_alive(self):
        opened, _ = self.morning()
        card = self.issue(opened['session_id'], 'only')
        _, prepared = self.prepare_ticket(card, 'held')
        self.assertEqual(prepared['next'], 'A')
        self.assertEqual(self.get('/junction/start?start_id=held', 202)['status'], 'prepared')


class TestExpirePreparation(PolicyTestCase):
    POLICY = 'expire_preparation'

    def test_flip_disqualifies_unused(self):
        opened, installed = self.morning()
        self.assertEqual(installed['policy'], 'expire_preparation')
        session = opened['session_id']
        jia = self.issue(session, 'jia')
        bing = self.issue(session, 'bing')
        self.prepare_ticket(jia, 'jia-ticket')
        self.prepare_ticket(bing, 'bing-ticket')
        self.request('/junction/start', {'ticket_id': 'bing-ticket', 'next': 'A'})
        flipped = self.request('/junction/flip', {'session_id': session,
                                                  'request_id': 'flip'})
        self.assertEqual(flipped['next'], 'B')
        # Jia's unused preparation is disqualified by the flip.
        self.get('/junction/start?start_id=jia-ticket', 409)
        self.request('/junction/start', {'ticket_id': 'jia-ticket', 'next': 'A'}, 409)
        # Jia can still prepare again from the original slip and start on B.
        again = self.request('/junction/prepare', {
            'ticket_id': 'jia-ticket-2',
            'junction_visit': {'session_id': session, 'card_id': jia['card_id'], 'seq': 1},
        })
        self.assertEqual(again['next'], 'B')
        self.request('/junction/start', {'ticket_id': 'jia-ticket-2', 'next': 'B'})
        self.request('/visits/step', {'card_id': jia['card_id'], 'next': 'B',
                                      'start_id': 'jia-ticket-2'})
        reply = self.request('/visits/step', {'card_id': bing['card_id'], 'next': 'A',
                                              'start_id': 'bing-ticket'})
        self.assertEqual(reply['seq'], 2)
        for card in (jia, bing):
            for node in ('T', 'C', 'X'):
                self.step(card, node)
        report = self.close_session(session)
        self.assertEqual({item['card']['card_id']: item['walk'] for item in report['cards']},
                         {jia['card_id']: ['S', 'J', 'B', 'T', 'C', 'X'],
                          bing['card_id']: ['S', 'J', 'A', 'T', 'C', 'X']})
