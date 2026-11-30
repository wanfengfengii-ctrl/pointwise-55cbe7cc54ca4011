from dataclasses import dataclass


@dataclass(frozen=True)
class GalleryNode:
    id: str


def require_node_id(value, field='node'):
    if (not isinstance(value, str) or not value or value != value.strip()
            or not value.isprintable()):
        raise ValueError(f'{field} must be a nonempty printable identifier')
    return value


def normalize_nodes(raw):
    if not isinstance(raw, list) or not raw:
        raise ValueError('nodes must be a nonempty array')
    nodes = {}
    for value in raw:
        node_id = require_node_id(value)
        if node_id in nodes:
            raise ValueError(f'duplicate node: {node_id}')
        nodes[node_id] = GalleryNode(node_id)
    return dict(sorted(nodes.items()))
