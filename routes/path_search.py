from collections import deque

from layout.passages import Passage


def shortest_segment(passages: tuple[Passage, ...], start, goal):
    if start == goal:
        return (start,)
    adjacency = {}
    for passage in passages:
        if passage.open:
            adjacency.setdefault(passage.source, []).append(passage.target)

    predecessor = {start: None}
    pending = deque([start])
    while pending:
        node = pending.popleft()
        # Expansion order gives equal-length paths their full sequence order.
        for successor in sorted(adjacency.get(node, ())):
            if successor in predecessor:
                continue
            predecessor[successor] = node
            if successor == goal:
                path = [goal]
                while path[-1] != start:
                    path.append(predecessor[path[-1]])
                return tuple(reversed(path))
            pending.append(successor)
    return None
