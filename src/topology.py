from dataclasses import dataclass


@dataclass(frozen=True)
class Params:
    """Represents connection parameters."""

    delay_ms: float  # minimal time between sending and delivering message
    packet_loss: float  # percent of messages to be dropped (0.0 - 1.0)

    def __post_init__(self) -> None:
        if self.delay_ms < 0:
            raise ValueError(f"delay_ms must be >= 0, got {self.delay_ms}.")
        if not (0.0 <= self.packet_loss <= 1.0):
            raise ValueError(
                f"packet_loss must be in [0.0, 1.0], got {self.packet_loss}.",
            )


@dataclass(frozen=True)
class Edge:
    """Represents one, bidirectional edge."""

    a: str
    b: str
    params: Params

    def __post_init__(self) -> None:
        if self.a == self.b:
            raise ValueError(f"Self-loop not allowed on node '{self.a}'.")


class Topology:
    def __init__(self, edges: list[Edge]) -> None:
        adj: dict[str, dict[str, Params]] = {}

        for edge in edges:

            if edge.b in adj.get(edge.a, {}):
                raise ValueError(f"Duplicated edge between '{edge.a}' and '{edge.b}'.")

            if edge.a not in adj:
                adj[edge.a] = {}
            if edge.b not in adj:
                adj[edge.b] = {}
            adj[edge.a][edge.b] = edge.params
            adj[edge.b][edge.a] = edge.params

        self._adj = adj

    @property
    def nodes(self) -> set[str]:
        """Set of nodes in network."""
        return set(self._adj.keys())

    def get_edge(self, a: str, b: str) -> Params | None:
        """Get edge parameters between `a` and `b`."""
        if self._adj.get(a, {}).get(b):
            return self._adj[a][b]

        return None

    def get_peers(self, a: str) -> set[str]:
        """Retrieve neighours of `a`."""
        return set(self._adj.get(a, {}).keys())
