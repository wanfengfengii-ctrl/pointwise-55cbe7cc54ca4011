"""Validate a trial turnout against a frozen layout and its fixed route."""
from dataclasses import dataclass

from layout.editions import LayoutEdition
from layout.nodes import require_node_id
from layout.passages import has_open_passage, open_successors
from layout.sign_positions import find_sign_position


class TurnoutConflict(RuntimeError):
    pass


@dataclass(frozen=True)
class TurnoutRequest:
    sign_id: str
    alternate: str
    merge: str


def parse_turnout(payload):
    if not isinstance(payload, dict):
        raise TurnoutConflict('turnout must be an object')
    try:
        return TurnoutRequest(
            require_node_id(payload.get('sign_id'), 'turnout.sign_id'),
            require_node_id(payload.get('alternate'), 'turnout.alternate'),
            require_node_id(payload.get('merge'), 'turnout.merge'),
        )
    except ValueError as error:
        raise TurnoutConflict(str(error)) from error


def branch_path(edition: LayoutEdition, session, junction, start, merge):
    """Walk one branch using frozen open edges and the remaining installed arrows.

    The first move leaves the junction; afterwards the walker follows the same
    guidance a visitor would, until it stands at ``merge``.  It may not return to
    the junction, repeat a node, or run out of a unique public direction.
    """
    if start == merge:
        return (start,)
    path = [start]
    position = start
    visited = {junction, start}
    while position != merge:
        successors = open_successors(edition.passages, position)
        if not successors:
            raise TurnoutConflict(f'no open passage onward from {position}')
        sign = find_sign_position(edition.sign_positions, position)
        if sign is not None:
            target = session.installed_signs.destination(sign.id)
            if target is None or not has_open_passage(edition.passages, position, target):
                raise TurnoutConflict(f'no effective public arrow at {position}')
            position = target
        elif len(successors) == 1:
            position = successors[0]
        else:
            raise TurnoutConflict(f'no unique public direction at {position}')
        if position in visited:
            raise TurnoutConflict(f'{start} reaches {position} again before {merge}')
        visited.add(position)
        path.append(position)
    return tuple(path)


def _check_branch(stops, exit_node, junction, branch, merge):
    if branch.count(merge) != 1:
        raise TurnoutConflict(f'{merge} is reached more than once')
    for node in branch:
        if node == merge:
            break
        if node == junction:
            raise TurnoutConflict(f'both directions must leave {junction}')
        if node in stops:
            raise TurnoutConflict(f'{node} is a mandatory stop before the merge')
        if node == exit_node:
            raise TurnoutConflict(f'{exit_node} is reached before the merge')


def validate_turnout(edition: LayoutEdition, session, commitment, request: TurnoutRequest):
    """Return ``(junction, initial, initial_path, alternate_path)`` or raise.

    The trial sign must be an installed public sign that the fixed route passes
    after the entry and before the exit.  Both directions leave that junction and
    reach ``merge`` without passing a mandatory stop, the exit or the junction.
    """
    sign = next((item for item in edition.sign_positions.values()
                 if item.id == request.sign_id), None)
    if sign is None or sign.id not in dict(session.installed_signs.entries):
        raise TurnoutConflict(f'{request.sign_id} is not an installed public sign')
    if request.alternate not in edition.nodes or request.merge not in edition.nodes:
        raise TurnoutConflict('turnout refers to a node absent from this layout')
    if sign.node not in commitment.path[1:-1]:
        raise TurnoutConflict(f'{request.sign_id} is not on the fixed route before the exit')

    initial = dict(session.installed_signs.entries)[sign.id]
    if request.alternate == initial:
        raise TurnoutConflict('both directions must leave the junction differently')
    if request.merge == sign.node:
        raise TurnoutConflict('the junction cannot be its own merge')
    for first in (initial, request.alternate):
        if not has_open_passage(edition.passages, sign.node, first):
            raise TurnoutConflict(f'no open passage from {sign.node} to {first}')

    stops = commitment.stops
    initial_path = branch_path(edition, session, sign.node, initial, request.merge)
    alternate_path = branch_path(edition, session, sign.node, request.alternate, request.merge)
    for branch in (initial_path, alternate_path):
        _check_branch(stops.stops, stops.exit, sign.node, branch, request.merge)
    return sign.node, initial, initial_path, alternate_path
