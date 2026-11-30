from layout.editions import get_edition
from routes.commitments import save_route_commitment
from routes.path_search import shortest_segment
from routes.sign_orders import SignOrderConflict, build_sign_order
from routes.stops import parse_stops, validate_exit_order


class RouteConflict(RuntimeError):
    pass


def plan_route(connection, edition_id, payload):
    edition = get_edition(connection, edition_id)
    stops = parse_stops(payload)
    checkpoints = (stops.entry, *stops.stops, stops.exit)
    for node in checkpoints:
        if node not in edition.nodes:
            raise RouteConflict(f'route point is absent from this layout: {node}')

    path = [stops.entry]
    for source, target in zip(checkpoints, checkpoints[1:]):
        segment = shortest_segment(edition.passages, source, target)
        if segment is None:
            raise RouteConflict(f'no open route from {source} to {target}')
        path.extend(segment[1:])
    path = tuple(path)
    try:
        validate_exit_order(path, stops)
        sign_order = build_sign_order(edition, path)
    except (ValueError, SignOrderConflict) as error:
        raise RouteConflict(str(error)) from error
    return save_route_commitment(connection, edition_id, stops, path, sign_order)
