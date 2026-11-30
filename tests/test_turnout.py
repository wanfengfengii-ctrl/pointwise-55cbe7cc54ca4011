from tests.support import GalleryTestCase, NORMAL_SIGNS, passage

TURNOUT = {'sign_id': 'J-public', 'alternate': 'B', 'merge': 'T'}


class TestTurnout(GalleryTestCase):
    def open_turnout(self, turnout=TURNOUT, route=None, client=None):
        if route is None:
            route = self.prepare(client=client)
        opened = self.request('/open', {
            'route_id': route['route_id'], 'installed_signs': route['sign_order'],
            'turnout': turnout,
        }, client=client)
        return route, opened

    def install(self, opened, client=None):
        return self.request('/junction/install', {'turnout': opened['turnout']}, client=client)

    def junction(self, card, seq):
        """Step up to J and return the junction visit slip."""
        reply = self.step(card, 'J')
        assert reply['next'] is None and reply['departed'] is False, reply
        assert reply['junction_visit'] == {
            'session_id': card['session_id'], 'card_id': card['card_id'], 'seq': seq,
        }, reply
        return reply['junction_visit']

    def test_opening_turnout_shape(self):
        route, opened = self.open_turnout()
        self.assertEqual(opened['turnout'], {
            'session_id': opened['session_id'], 'sign_id': 'J-public', 'junction': 'J',
            'initial': 'A', 'alternate': 'B', 'merge': 'T',
        })
        self.assertEqual(opened['installed_signs'], NORMAL_SIGNS)
        self.assertEqual(opened['route_id'], route['route_id'])
        installed = self.install(opened)
        self.assertEqual(installed['turnout'], opened['turnout'])
        self.assertIn(installed['policy'], ('honor_preparation', 'expire_preparation'))
        self.assertEqual(self.install(opened), installed)
        self.request('/junction/install', {'turnout': dict(
            opened['turnout'], alternate='C')}, 409)

    def test_turnout_merge_before_stop_rejected(self):
        route = self.prepare()
        self.request('/open', {'route_id': route['route_id'], 'installed_signs': NORMAL_SIGNS,
                               'turnout': dict(TURNOUT, merge='C')}, 409)
        # Nothing opened: no session exists yet.
        self.issue(1, 'no-session', 409)
        self.request('/open', {'route_id': route['route_id'], 'installed_signs': NORMAL_SIGNS,
                               'turnout': dict(TURNOUT, alternate='T')}, 409)

    def test_turnout_must_be_on_route(self):
        route = self.prepare()
        for turnout in (dict(TURNOUT, sign_id='unlisted'),
                        dict(TURNOUT, sign_id='J-public', alternate='A'),
                        dict(TURNOUT, sign_id='J-public', merge='S')):
            with self.subTest(turnout=turnout):
                self.request('/open', {'route_id': route['route_id'],
                                       'installed_signs': NORMAL_SIGNS,
                                       'turnout': turnout}, 409)

    def test_both_directions_report(self):
        route, opened = self.open_turnout()
        self.install(opened)
        session = opened['session_id']
        first = self.issue(session, 'jia')
        second = self.issue(session, 'yi')
        visit_first = self.junction(first, 1)
        visit_second = self.junction(second, 1)
        self.assertEqual(visit_first['card_id'], first['card_id'])

        ticket_a = self.request('/junction/prepare', {
            'ticket_id': 'A-ticket', 'junction_visit': visit_first,
        })
        self.assertEqual(ticket_a['next'], 'A')
        self.assertEqual(ticket_a['ticket_id'], 'A-ticket')
        start_a = self.request('/junction/start', {'ticket_id': 'A-ticket', 'next': 'A'})
        self.assertEqual(start_a['start_id'], 'A-ticket')
        self.assertEqual(start_a['junction_visit'], visit_first)
        self.assertEqual(self.get('/junction/start?start_id=A-ticket'), start_a)

        flipped = self.request('/junction/flip', {'session_id': session, 'request_id': 'flip-1'})
        self.assertEqual(flipped['next'], 'B')
        self.assertEqual(self.request('/junction/flip', {
            'session_id': session, 'request_id': 'flip-1'}), flipped)
        self.request('/junction/flip', {'session_id': session, 'request_id': 'flip-2'}, 409)

        ticket_b = self.request('/junction/prepare', {
            'ticket_id': 'B-ticket', 'junction_visit': visit_second,
        })
        self.assertEqual(ticket_b['next'], 'B')
        self.request('/junction/start', {'ticket_id': 'B-ticket', 'next': 'B'})

        # The gallery receives B first, then the earlier A report.
        reply_b = self.request('/visits/step', {'card_id': second['card_id'], 'next': 'B',
                                                'start_id': 'B-ticket'})
        reply_a = self.request('/visits/step', {'card_id': first['card_id'], 'next': 'A',
                                                'start_id': 'A-ticket'})
        self.assertEqual((reply_b['position'], reply_b['seq']), ('B', 2))
        self.assertEqual((reply_a['position'], reply_a['seq']), ('A', 2))
        for card, branch in ((first, 'A'), (second, 'B')):
            for node in ('T', 'C', 'X'):
                self.step(card, node)
        report = self.close_session(session)
        walks = {item['card']['card_id']: item['walk'] for item in report['cards']}
        self.assertEqual(walks[first['card_id']], ['S', 'J', 'A', 'T', 'C', 'X'])
        self.assertEqual(walks[second['card_id']], ['S', 'J', 'B', 'T', 'C', 'X'])
        for item in report['cards']:
            self.assertEqual(item['visited_stops'], ['T', 'C'])

    def test_plain_step_cannot_leave_junction(self):
        route, opened = self.open_turnout()
        self.install(opened)
        card = self.issue(opened['session_id'], 'plain')
        self.junction(card, 1)
        self.step(card, 'A', 409)
        self.request('/visits/step', {'card_id': card['card_id'], 'next': 'A'}, 409)
        self.request('/visits/step', {'card_id': card['card_id'], 'next': 'A',
                                      'start_id': 'never-prepared'}, 202)

    def test_unknown_ticket_and_mismatch(self):
        route, opened = self.open_turnout()
        self.install(opened)
        card = self.issue(opened['session_id'], 'mismatch')
        visit = self.junction(card, 1)
        self.request('/junction/prepare', {'ticket_id': 'T1',
                                           'junction_visit': dict(visit, seq=2)}, 409)
        self.request('/junction/prepare', {'ticket_id': 'T1', 'junction_visit': visit})
        self.get('/junction/start?start_id=absent', 404)
        self.get('/junction/start?start_id=T1', 202)
        self.request('/junction/start', {'ticket_id': 'T1', 'next': 'B'}, 409)
        started = self.request('/junction/start', {'ticket_id': 'T1', 'next': 'A'})
        self.request('/junction/abandon', {'ticket_id': 'T1'}, 409)
        self.request('/visits/step', {'card_id': card['card_id'], 'next': 'B',
                                      'start_id': 'T1'}, 409)
        # A second start for the same arrival is refused.
        self.request('/junction/prepare', {'ticket_id': 'T2', 'junction_visit': visit})
        self.request('/junction/start', {'ticket_id': 'T2', 'next': 'A'}, 409)
        reply = self.request('/visits/step', {'card_id': card['card_id'], 'next': 'A',
                                              'start_id': 'T1'})
        self.assertEqual((reply['position'], reply['seq']), ('A', 2))
        # A replayed arrival report takes the first response even after departure.
        self.assertEqual(self.request('/visits/step', {
            'card_id': card['card_id'], 'next': 'A', 'start_id': 'T1'}), reply)
        for node in ('T', 'C', 'X'):
            self.step(card, node)
        self.assertEqual(self.request('/visits/step', {
            'card_id': card['card_id'], 'next': 'A', 'start_id': 'T1'}), reply)

    def test_abandon_then_reprepare(self):
        route, opened = self.open_turnout()
        self.install(opened)
        card = self.issue(opened['session_id'], 'abandoner')
        visit = self.junction(card, 1)
        self.request('/junction/prepare', {'ticket_id': 'old', 'junction_visit': visit})
        self.assertEqual(self.request('/junction/abandon', {'ticket_id': 'old'}),
                         {'ticket_id': 'old', 'status': 'abandoned'})
        self.assertEqual(self.request('/junction/abandon', {'ticket_id': 'old'}),
                         {'ticket_id': 'old', 'status': 'abandoned'})
        self.request('/junction/start', {'ticket_id': 'old', 'next': 'A'}, 409)
        self.get('/junction/start?start_id=old', 409)
        again = self.request('/junction/prepare', {'ticket_id': 'new', 'junction_visit': visit})
        self.assertEqual(again['next'], 'A')
        self.request('/junction/start', {'ticket_id': 'new', 'next': 'A'})
        reply = self.request('/visits/step', {'card_id': card['card_id'], 'next': 'A',
                                              'start_id': 'new'})
        self.assertEqual(reply['seq'], 2)

    def test_normal_session_has_no_junction(self):
        session = self.open_normal()
        card = self.issue(session, 'ordinary')
        reply = self.step(card, 'J')
        self.assertEqual(reply['next'], 'A')
        self.assertNotIn('junction_visit', reply)

    def test_merge_at_exit(self):
        layout = {
            'nodes': ['S', 'J', 'A', 'B', 'X'],
            'passages': [passage('S', 'J'), passage('J', 'A'), passage('J', 'B'),
                         passage('A', 'X'), passage('B', 'X')],
            'sign_positions': [{'id': 'J-public', 'node': 'J', 'capacity': 'dual'}],
        }
        route = self.prepare(layout, {'entry': 'S', 'stops': [], 'exit': 'X'})
        self.assertEqual(route['path'], ['S', 'J', 'A', 'X'])
        opened = self.request('/open', {
            'route_id': route['route_id'], 'installed_signs': route['sign_order'],
            'turnout': {'sign_id': 'J-public', 'alternate': 'B', 'merge': 'X'},
        })
        self.assertEqual(opened['turnout']['merge'], 'X')
        self.install(opened)
        session = opened['session_id']
        jia = self.issue(session, 'jia-exit')
        yi = self.issue(session, 'yi-exit')
        jia_visit = self.junction(jia, 1)
        yi_visit = self.junction(yi, 1)
        self.request('/junction/prepare', {'ticket_id': 'a', 'junction_visit': jia_visit})
        self.request('/junction/start', {'ticket_id': 'a', 'next': 'A'})
        self.request('/junction/flip', {'session_id': session, 'request_id': 'f'})
        self.request('/junction/prepare', {'ticket_id': 'b', 'junction_visit': yi_visit})
        self.request('/junction/start', {'ticket_id': 'b', 'next': 'B'})
        a = self.request('/visits/step', {'card_id': jia['card_id'], 'next': 'A',
                                          'start_id': 'a'})
        b = self.request('/visits/step', {'card_id': yi['card_id'], 'next': 'B',
                                          'start_id': 'b'})
        self.assertEqual((a['position'], a['next'], a['departed']), ('A', 'X', False))
        self.assertEqual((b['position'], b['next'], b['departed']), ('B', 'X', False))
        self.assertEqual(a['visited_stops'], [])
        self.assertTrue(self.step(jia, 'X')['departed'])
        self.assertTrue(self.step(yi, 'X')['departed'])
        report = self.close_session(session)
        self.assertEqual({item['card']['card_id']: item['walk'] for item in report['cards']},
                         {jia['card_id']: ['S', 'J', 'A', 'X'],
                          yi['card_id']: ['S', 'J', 'B', 'X']})

    def test_session_opened_without_turnout_stays_plain(self):
        route = self.prepare()
        plain = self.open_route(route)
        trial = self.request('/open', {
            'route_id': route['route_id'], 'installed_signs': route['sign_order'],
            'turnout': TURNOUT,
        })
        self.install(trial)
        card = self.issue(plain, 'plain-card')
        reply = self.step(card, 'J')
        self.assertEqual((reply['next'], reply['departed']), ('A', False))
        self.assertNotIn('junction_visit', reply)
        self.step(card, 'A')
        self.request('/junction/prepare', {'ticket_id': 'x', 'junction_visit': {
            'session_id': plain, 'card_id': card['card_id'], 'seq': 1}}, 409)
