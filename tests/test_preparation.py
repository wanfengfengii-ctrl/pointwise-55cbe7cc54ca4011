from copy import deepcopy

from tests.request_fixture import DeferredPost
from tests.support import GalleryTestCase, NORMAL_SIGNS, NORMAL_WALK, load_sample, passage


class TestPreparation(GalleryTestCase):
    def test_equal_routes(self):
        route = self.prepare(route={'entry': 'S', 'stops': ['T'], 'exit': 'X'})
        self.assertEqual(route['path'], list(NORMAL_WALK))
        self.assertEqual(route['steps'], 5)
        self.assertEqual(route['sign_order'], NORMAL_SIGNS)
        session = self.request('/open', {
            'route_id': route['route_id'], 'installed_signs': NORMAL_SIGNS,
        })
        self.assertEqual(session['installed_signs'], NORMAL_SIGNS)
        self.assertEqual(session['route_id'], route['route_id'])

    def test_layout_integrity(self):
        sample = load_sample()
        for error in ('dangling endpoint', 'duplicate node', 'duplicate sign id',
                      'duplicate sign node', 'missing open flag', 'nonboolean open flag'):
            with self.subTest(error=error):
                bad = deepcopy(sample['layout'])
                if error == 'dangling endpoint':
                    bad['passages'].append(passage('J', 'Z'))
                elif error == 'duplicate node':
                    bad['nodes'].append('J')
                elif error == 'duplicate sign id':
                    bad['sign_positions'].append({'id': 'J-public', 'node': 'C', 'capacity': 'dual'})
                elif error == 'duplicate sign node':
                    bad['sign_positions'].append({'id': 'another', 'node': 'J', 'capacity': 'dual'})
                elif error == 'missing open flag':
                    del bad['passages'][0]['open']
                else:
                    bad['passages'][0]['open'] = 1
                self.request('/layouts/freeze', bad, 400)
        with self.database.read() as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM layout_editions').fetchone()[0], 0)
        route = self.prepare(sample['layout'], sample['route'])
        self.assertEqual(route['path'], list(NORMAL_WALK))
        self.open_route(route)

    def test_edition_isolation(self):
        sample = load_sample()
        first = self.request('/layouts/freeze', sample['layout'])
        changed = deepcopy(sample['layout'])
        next(edge for edge in changed['passages'] if edge['id'] == 'left')['open'] = False
        second = self.request('/layouts/freeze', changed)
        self.assertNotEqual(first['edition_id'], second['edition_id'])
        original = self.request('/routes', dict(sample['route'], edition_id=first['edition_id']))
        latest = self.request('/routes', dict(sample['route'], edition_id=second['edition_id']))
        self.assertEqual(original['path'], list(NORMAL_WALK))
        self.assertEqual(latest['path'], ['S', 'J', 'B', 'T', 'C', 'X'])
        self.assertEqual(latest['sign_order'], [{'sign_id': 'J-public', 'next': 'B'}])

    def test_tie_order(self):
        sample = load_sample()
        first = self.prepare(sample['layout'], sample['route'])
        sample['layout']['passages'].reverse()
        second = self.prepare(sample['layout'], sample['route'])
        for route in (first, second):
            self.assertEqual(route['path'], list(NORMAL_WALK))
            self.assertEqual(route['sign_order'], NORMAL_SIGNS)
            self.assertEqual(route['steps'], 5)

    def test_sign_conflict(self):
        layout = {
            'nodes': ['S', 'J', 'A', 'B', 'X'],
            'passages': [passage('S', 'J'), passage('J', 'A'), passage('A', 'J'),
                         passage('J', 'B'), passage('B', 'X')],
            'sign_positions': [{'id': 'junction', 'node': 'J', 'capacity': 'single'}],
        }
        edition = self.request('/layouts/freeze', layout)
        payload = {'edition_id': edition['edition_id'], 'entry': 'S', 'stops': ['A', 'B'], 'exit': 'X'}
        self.request('/routes', payload, 409)
        with self.database.read() as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM route_commitments').fetchone()[0], 0)
        normal = self.request('/routes', dict(payload, stops=['B']))
        self.assertEqual(normal['path'], ['S', 'J', 'B', 'X'])
        self.open_route(normal)

    def test_unmarked_junction(self):
        sample = load_sample()
        sample['layout']['sign_positions'] = []
        edition = self.request('/layouts/freeze', sample['layout'])
        self.request('/routes', dict(sample['route'], edition_id=edition['edition_id']), 409)

    def test_unreachable(self):
        sample = load_sample()
        original = self.prepare(sample['layout'], sample['route'])
        self.assertEqual(original['path'], list(NORMAL_WALK))
        next(edge for edge in sample['layout']['passages'] if edge['id'] == 'talk-exit')['open'] = False
        edition = self.request('/layouts/freeze', sample['layout'])
        self.request('/routes', dict(sample['route'], edition_id=edition['edition_id']), 409)
        with self.database.read() as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM route_commitments').fetchone()[0], 1)

    def test_directed_edge(self):
        edition = self.request('/layouts/freeze', {
            'nodes': ['S', 'T', 'X'], 'sign_positions': [],
            'passages': [passage('S', 'T'), passage('T', 'X', False), passage('X', 'T')],
        })
        self.request('/routes', {'edition_id': edition['edition_id'], 'entry': 'S',
                                 'stops': ['T'], 'exit': 'X'}, 409)

    def test_missing_sign(self):
        route = self.prepare()
        self.request('/open', {'route_id': route['route_id'], 'installed_signs': []}, 409)
        approval = DeferredPost(self.api, '/open', {
            'route_id': route['route_id'], 'installed_signs': NORMAL_SIGNS,
        })
        self.issue(1, 'first-card', 409)
        status, opened = approval.release()
        self.assertEqual(status, 200, opened)
        self.assertEqual(opened['session_id'], 1)
        self.assertEqual(self.issue(opened['session_id'], 'first-card')['commitment']['path'], list(NORMAL_WALK))

    def test_wrong_sign(self):
        route = self.prepare()
        invalid_faces = [
            [{'sign_id': 'J-public', 'next': 'B'}],
            [*NORMAL_SIGNS, *NORMAL_SIGNS],
            [*NORMAL_SIGNS, {'sign_id': 'unlisted', 'next': 'C'}],
        ]
        for installed in invalid_faces:
            with self.subTest(installed=installed):
                self.request('/open', {'route_id': route['route_id'], 'installed_signs': installed}, 409)
        self.issue(1, 'only-after-confirmation', 409)
        opened = self.request('/open', {'route_id': route['route_id'], 'installed_signs': NORMAL_SIGNS})
        self.assertEqual(opened['session_id'], 1)
        self.assertEqual(opened['installed_signs'], NORMAL_SIGNS)
        self.issue(opened['session_id'], 'only-after-confirmation')

    def test_empty_install(self):
        route = self.prepare({'nodes': ['S', 'X'], 'passages': [passage('S', 'X')],
                              'sign_positions': []}, {'entry': 'S', 'stops': [], 'exit': 'X'})
        self.assertEqual(route['sign_order'], [])
        self.assertEqual(route['path'], ['S', 'X'])
        card = self.issue(self.open_route(route), 'direct-card')
        self.assertTrue(self.step(card, 'X')['departed'])

    def test_unknown_edition_and_early_exit(self):
        request = {'edition_id': 999, 'entry': 'S', 'stops': ['T'], 'exit': 'X'}
        self.request('/routes', request, 404)
        edition = self.request('/layouts/freeze', {
            'nodes': ['S', 'T', 'X'], 'sign_positions': [],
            'passages': [passage('S', 'X'), passage('X', 'T'), passage('T', 'X')],
        })
        self.request('/routes', dict(request, edition_id=edition['edition_id']), 409)

    def test_public_faces_at_both_sign_capacities(self):
        forks = load_sample('forks.json')
        for capacity, junction in (('single', 'J'), ('dual', 'K')):
            with self.subTest(capacity=capacity):
                sample = forks[capacity]
                edition = self.request('/layouts/freeze', sample['layout'])
                self.assertEqual(edition['sign_positions'][0]['capacity'], capacity)
                for route_key, expected in (('touch_route', 'A'), ('talk_route', 'B')):
                    route = self.request('/routes', dict(sample[route_key], edition_id=edition['edition_id']))
                    self.assertEqual(route['path'], ['S', junction, expected, 'X'])
                    self.assertEqual(route['sign_order'], [{'sign_id': f'{junction}-public', 'next': expected}])
                    card = self.issue(self.open_route(route), f'{junction}-{expected}')
                    self.assertEqual(self.step(card, junction)['next'], expected)
                    self.step(card, expected)
                    self.assertTrue(self.step(card, 'X')['departed'])
