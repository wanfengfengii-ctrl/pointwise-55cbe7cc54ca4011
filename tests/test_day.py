import json
import unittest

from tests.request_fixture import DeferredPost
from tests.support import GalleryTestCase, NORMAL_SIGNS, NORMAL_WALK, load_sample, running_process


class TestGalleryDay(GalleryTestCase):
    def test_full_day(self):
        sample = load_sample()
        route = self.prepare(sample['layout'], sample['route'])
        expected = {'path': list(NORMAL_WALK), 'steps': 5, 'sign_order': NORMAL_SIGNS}
        actual = {key: route[key] for key in expected}
        self.assertEqual(actual, expected)

        withheld = DeferredPost(self.api, '/open', {
            'route_id': route['route_id'], 'installed_signs': NORMAL_SIGNS,
        })
        self.issue(1, 'morning-card', 409)
        status, opening = withheld.release()
        self.assertEqual((status, opening['installed_signs']), (200, NORMAL_SIGNS))
        session = opening['session_id']
        card = self.issue(session, 'morning-card')
        first = self.step(card, 'J')
        self.assertEqual((first['seq'], first['next']), (1, 'A'))
        self.step(card, 'B', 409)
        second = self.step(card, 'A')
        self.assertEqual(second['seq'], 2)
        self.step(card, 'T')
        self.assertEqual(self.close_session(session, 409)['pending_cards'], [card['card_id']])
        fourth = self.step(card, 'C')
        self.assertEqual((fourth['next'], fourth['departed']), ('X', False))
        exit_step = self.step(card, 'X')
        self.assertTrue(exit_step['departed'])
        report = self.close_session(session)
        self.stop_server()
        with running_process(self.db_path) as restarted:
            reread = self.get('/reports/' + report['report_id'], client=restarted)
            self.assertEqual(reread, report)
            self.assertEqual(self.issue(session, 'morning-card', client=restarted), card)

        self.assertEqual(len(reread['cards']), 1)
        saved = reread['cards'][0]
        downstream_expected = {
            'walk': ['S', 'J', 'A', 'T', 'C', 'X'],
            'visited_stops': ['T', 'C'], 'exit': 'X', 'departure_seq': 5, 'printed_card_matches': True,
        }
        downstream_actual = {
            'walk': saved['walk'], 'visited_stops': saved['visited_stops'],
            'exit': saved['departure']['position'], 'departure_seq': saved['departure']['seq'],
            'printed_card_matches': saved['card'] == card,
        }
        self.assertEqual(downstream_actual, downstream_expected)
        observation = {
            'case_id': 'v5', 'input': sample, 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['routes/path_search.py', 'routes/sign_orders.py', 'routes/opening.py',
                           'cards/issuance.py', 'visits/movement.py', 'closing/freeze.py'],
            'oracle': '手算 J 的两条支路各两步到 T，A 在 B 前。逐边数五步，必到 T、C 后在 X 离场。',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(observation, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == '__main__':
    unittest.main()
