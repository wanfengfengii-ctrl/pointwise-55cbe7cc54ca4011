import json
from dataclasses import asdict, dataclass

from layout.nodes import GalleryNode, normalize_nodes
from layout.passages import Passage, normalize_passages
from layout.sign_positions import SignPosition, normalize_sign_positions


LAYOUT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS layout_editions (
    edition_id INTEGER PRIMARY KEY,
    snapshot TEXT NOT NULL
);
'''


class EditionNotFound(LookupError):
    pass


@dataclass(frozen=True)
class LayoutEdition:
    edition_id: int
    nodes: dict[str, GalleryNode]
    passages: tuple[Passage, ...]
    sign_positions: dict[str, SignPosition]

    def to_payload(self):
        return {
            'edition_id': self.edition_id,
            'nodes': list(self.nodes),
            'passages': [asdict(passage) for passage in self.passages],
            'sign_positions': [asdict(sign) for sign in self.sign_positions.values()],
        }


def freeze_layout(connection, payload):
    nodes = normalize_nodes(payload.get('nodes'))
    passages = normalize_passages(payload.get('passages'), nodes)
    signs = normalize_sign_positions(payload.get('sign_positions'), nodes)
    snapshot = {
        'nodes': list(nodes),
        'passages': [asdict(passage) for passage in passages],
        'sign_positions': [asdict(sign) for sign in signs.values()],
    }
    inserted = connection.execute(
        'INSERT INTO layout_editions (snapshot) VALUES (?)',
        (json.dumps(snapshot, ensure_ascii=False),),
    )
    return LayoutEdition(inserted.lastrowid, nodes, passages, signs)


def get_edition(connection, edition_id):
    row = connection.execute(
        'SELECT snapshot FROM layout_editions WHERE edition_id = ?', (edition_id,),
    ).fetchone()
    if row is None:
        raise EditionNotFound(f'unknown layout edition: {edition_id}')
    snapshot = json.loads(row['snapshot'])
    signs = [SignPosition(**sign) for sign in snapshot['sign_positions']]
    return LayoutEdition(
        edition_id,
        {node: GalleryNode(node) for node in snapshot['nodes']},
        tuple(Passage(**passage) for passage in snapshot['passages']),
        {sign.node: sign for sign in signs},
    )
