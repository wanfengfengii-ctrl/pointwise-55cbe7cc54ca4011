from dataclasses import dataclass

from layout.nodes import require_node_id


@dataclass(frozen=True)
class Passage:
    id: str
    source: str
    target: str
    open: bool


def normalize_passages(raw, nodes):
    if not isinstance(raw, list):
        raise ValueError('passages must be an array')
    passages = []
    ids = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError('each passage must be an object')
        passage_id = require_node_id(item.get('id'), 'passage id')
        source = require_node_id(item.get('source'), 'passage source')
        target = require_node_id(item.get('target'), 'passage target')
        opened = item.get('open')
        if source not in nodes or target not in nodes:
            raise ValueError(f'passage {passage_id} references an unknown node')
        if type(opened) is not bool:
            raise ValueError(f'passage {passage_id} needs a boolean open flag')
        if passage_id in ids:
            raise ValueError(f'duplicate passage: {passage_id}')
        ids.add(passage_id)
        passages.append(Passage(passage_id, source, target, opened))
    # Group the inspection records by origin, preserving their order at each origin.
    return tuple(sorted(passages, key=lambda passage: passage.source))


def open_successors(passages, source):
    return tuple(sorted({passage.target for passage in passages
                         if passage.source == source and passage.open}))


def has_open_passage(passages, source, target):
    return any(passage.open and passage.source == source and passage.target == target
               for passage in passages)
