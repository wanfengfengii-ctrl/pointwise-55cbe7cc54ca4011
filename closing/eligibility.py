from dataclasses import dataclass

from closing.reconcile import ReconciledCard


class CloseBlocked(RuntimeError):
    def __init__(self, pending_cards):
        super().__init__('one or more issued cards have not completed their visit')
        self.pending_cards = pending_cards


@dataclass(frozen=True)
class CloseEligibility:
    pending_cards: tuple[str, ...]

    def require_ready(self):
        if self.pending_cards:
            raise CloseBlocked(self.pending_cards)


def check_eligibility(cards: tuple[ReconciledCard, ...]):
    return CloseEligibility(tuple(card.original.card_id for card in cards if not card.complete()))
