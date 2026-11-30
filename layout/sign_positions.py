from dataclasses import dataclass

from layout.nodes import require_node_id


@dataclass(frozen=True)
class SignPosition:
    id: str
    node: str
    capacity: str


def normalize_sign_positions(raw, nodes):
    if not isinstance(raw, list):
        raise ValueError('sign_positions must be an array')
    positions = {}
    ids = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('each sign position must be an object')
        sign_id = require_node_id(item.get('id'), 'sign position id')
        node = require_node_id(item.get('node'), 'sign position node')
        capacity = item.get('capacity')
        if node not in nodes:
            raise ValueError(f'sign {sign_id} references an unknown node')
        if sign_id in ids or node in positions:
            raise ValueError(f'duplicate sign position: {sign_id} at {node}')
        if capacity not in ('single', 'dual'):
            raise ValueError(f'sign {sign_id} needs capacity single or dual')
        positions[node] = SignPosition(sign_id, node, capacity)
        ids.add(sign_id)
    return dict(sorted(positions.items()))


def find_sign_position(positions, node):
    return positions.get(node)
