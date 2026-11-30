from layout.editions import LayoutEdition
from layout.passages import has_open_passage, open_successors
from layout.sign_positions import find_sign_position
from routes.opening import OpenSession


class WrongTurn(RuntimeError):
    pass


def get_public_next(edition: LayoutEdition, session: OpenSession, position):
    sign = find_sign_position(edition.sign_positions, position)
    if sign is not None:
        target = session.installed_signs.destination(sign.id)
        if target is not None and has_open_passage(edition.passages, position, target):
            return target
        raise WrongTurn(f'no effective public arrow at {position}')

    successors = open_successors(edition.passages, position)
    if len(successors) != 1:
        raise WrongTurn(f'no unique public direction at {position}')
    return successors[0]


def validate_public_step(edition, session, position, target):
    if not has_open_passage(edition.passages, position, target):
        raise WrongTurn(f'no open direct passage from {position} to {target}')
    expected = get_public_next(edition, session, position)
    if target != expected:
        raise WrongTurn(f'public direction at {position} leads to {expected}')
