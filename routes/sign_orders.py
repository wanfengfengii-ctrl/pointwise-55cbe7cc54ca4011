from dataclasses import dataclass

from layout.nodes import require_node_id
from layout.passages import open_successors
from layout.sign_positions import find_sign_position


class SignOrderConflict(RuntimeError):
    pass


@dataclass(frozen=True)
class SignOrder:
    entries: tuple[tuple[str, str], ...]

    def to_payload(self):
        return [{'sign_id': sign_id, 'next': target} for sign_id, target in self.entries]

    @classmethod
    def from_payload(cls, entries):
        return cls(tuple((entry['sign_id'], entry['next']) for entry in entries))

    def destination(self, sign_id):
        return dict(self.entries).get(sign_id)


def build_sign_order(edition, path):
    directions = {}
    for node, target in zip(path, path[1:]):
        successors = open_successors(edition.passages, node)
        sign = find_sign_position(edition.sign_positions, node)
        if target not in successors:
            raise SignOrderConflict(f'{node} to {target} is not an open passage')
        if sign is None:
            if successors != (target,):
                raise SignOrderConflict(f'{node} has no unambiguous public direction')
            continue
        if sign.id in directions and directions[sign.id] != target:
            raise SignOrderConflict(f'{node} needs conflicting public arrows')
        directions[sign.id] = target
    return SignOrder(tuple(sorted(directions.items())))


def compare_installed_signs(order, installed):
    if not isinstance(installed, list):
        raise SignOrderConflict('installed_signs must be a complete array')
    expected = dict(order.entries)
    confirmed = {}
    for item in installed:
        if not isinstance(item, dict):
            raise SignOrderConflict('each installed sign must be an object')
        try:
            sign_id = require_node_id(item.get('sign_id'), 'installed sign id')
            target = require_node_id(item.get('next'), 'installed direction')
        except ValueError as error:
            raise SignOrderConflict(str(error)) from error
        if sign_id in confirmed:
            raise SignOrderConflict(f'duplicate installed sign: {sign_id}')
        if expected.get(sign_id) != target:
            raise SignOrderConflict(f'wrong installed direction for sign: {sign_id}')
        confirmed[sign_id] = target
    missing = sorted(expected.keys() - confirmed.keys())
    if missing:
        raise SignOrderConflict(f'missing installed signs: {", ".join(missing)}')
    return SignOrder(tuple(sorted(confirmed.items())))
