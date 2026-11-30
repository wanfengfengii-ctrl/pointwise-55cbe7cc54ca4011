from dataclasses import dataclass

from layout.nodes import require_node_id


@dataclass(frozen=True)
class RouteStops:
    entry: str
    stops: tuple[str, ...]
    exit: str


def parse_stops(payload):
    entry = require_node_id(payload.get('entry'), 'entry')
    exit_node = require_node_id(payload.get('exit'), 'exit')
    raw = payload.get('stops')
    if not isinstance(raw, list):
        raise ValueError('stops must be an ordered array')
    return RouteStops(entry, tuple(require_node_id(stop, 'stop') for stop in raw), exit_node)


def advance_stop_cursor(stops, cursor, position):
    while cursor < len(stops) and stops[cursor] == position:
        cursor += 1
    return cursor


def validate_exit_order(path, commitment):
    if not path or path[0] != commitment.entry or path[-1] != commitment.exit:
        raise ValueError('route endpoints do not match the commitment')
    cursor = 0
    for index, node in enumerate(path):
        cursor = advance_stop_cursor(commitment.stops, cursor, node)
        if node == commitment.exit:
            if index != len(path) - 1 or cursor != len(commitment.stops):
                raise ValueError('route reaches the exit before it can finish')
