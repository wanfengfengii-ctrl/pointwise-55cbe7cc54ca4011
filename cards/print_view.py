import json
from dataclasses import dataclass

from routes.commitments import RouteCommitment


@dataclass(frozen=True)
class PaperCardView:
    card_id: str
    request_id: str
    session_id: int
    batch: str
    commitment: RouteCommitment
    body: str

    def to_payload(self):
        return {
            'card_id': self.card_id,
            'request_id': self.request_id,
            'session_id': self.session_id,
            'batch': self.batch,
            'commitment': self.commitment.to_payload(),
            'body': self.body,
        }


def render_paper_card(card_id, request_id, session_id, batch, commitment):
    stops = commitment.stops
    stop_line = ' → '.join(stops.stops) if stops.stops else '直达出口'
    body = '\n'.join((
        f'榕桥社区展馆导览卡 {card_id}',
        f'场次 {session_id} · 路线 {commitment.route_id}',
        f'入口 {stops.entry}',
        f'必到 {stop_line}',
        f'出口 {stops.exit}',
    ))
    return PaperCardView(card_id, request_id, session_id, batch, commitment, body)


def encode_card_view(view):
    return json.dumps(view.to_payload(), ensure_ascii=False, sort_keys=True)


def decode_card_view(snapshot):
    fields = json.loads(snapshot)
    fields['commitment'] = RouteCommitment.from_payload(fields['commitment'])
    return PaperCardView(**fields)
