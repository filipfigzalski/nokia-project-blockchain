import asyncio
import contextlib
import logging
import multiprocessing as mp
import random
from dataclasses import dataclass

from client import DisconnectedError, Message, NodeEntry
from topology import Topology

log = logging.getLogger(__name__)


class _QueueClient:
    def __init__(self, node_id: str, in_q: mp.Queue, out_q: mp.Queue) -> None:
        self.node_id = node_id
        self._in_q = in_q
        self._out_q = out_q

    async def send(self, to: str, payload: str) -> None:
        """Send message to other client."""
        message = Message(sender=self.node_id, recipient=to, payload=payload)
        await asyncio.to_thread(self._out_q.put, message)

    async def receive(self) -> Message:
        """Wait for message from other client."""
        packet = await asyncio.to_thread(self._in_q.get)
        if packet is None:
            raise DisconnectedError(f"Node '{self.node_id}' disconnected.")
        return packet


def _child_bootstrap(
    node_id: str,  # id of given node
    peers: set[str],  # ids of peers
    in_q: mp.Queue,  # incoming messages: router -> node
    out_q: mp.Queue,  # outgoing messages: node -> router
    entry: NodeEntry,
) -> None:
    client = _QueueClient(node_id, in_q, out_q)
    with contextlib.suppress(DisconnectedError, KeyboardInterrupt):
        asyncio.run(entry(client, peers))


@dataclass
class _NodeHandle:
    process: mp.Process
    in_q: mp.Queue
    out_q: mp.Queue
    reader_task: asyncio.Task


class NodeRunningError(Exception):
    def __init__(self, node_id: str) -> None:
        super().__init__(f"Node '{node_id}' is already running.")


class NodeStoppedError(Exception):
    def __init__(self, node_id: str) -> None:
        super().__init__(f"Node '{node_id}' is already stopped.")


class NodeNotFoundError(Exception):
    def __init__(self, node_id: str) -> None:
        super().__init__(f"Node '{node_id}' does not exist.")


class Router:
    def __init__(self, topo: Topology, seed: int | None = None) -> None:
        self._topo = topo  # network topology
        self._rng = random.Random(seed)
        self._nodes: dict[str, _NodeHandle] = {}
        self._in_flight: set[asyncio.Task] = set()

    def start_node(self, node_id: str, entry: NodeEntry) -> None:
        """Start a node defined in `Topology`."""
        if node_id not in self._topo.nodes:
            raise NodeNotFoundError(node_id)
        if node_id in self._nodes:
            raise NodeRunningError(node_id)

        # prepare queues and peers for communication
        in_q: mp.Queue = mp.Queue()
        out_q: mp.Queue = mp.Queue()
        peers = self._topo.get_peers(node_id)

        # run node as separate process
        proc = mp.Process(
            target=_child_bootstrap,
            args=(node_id, peers, in_q, out_q, entry),
            daemon=True,
        )
        proc.start()

        # start forwarding outgoing messages from this node
        task = asyncio.create_task(self._forward_loop(node_id, out_q))

        self._nodes[node_id] = _NodeHandle(proc, in_q, out_q, task)

        log.info("Started node '%s'.", node_id)

    def start_all(self, entry: NodeEntry) -> None:
        """Start all nodes, skip already running ones."""
        for node_id in sorted(self._topo.nodes):
            with contextlib.suppress(NodeRunningError):
                self.start_node(node_id, entry)

    async def stop_node(self, node_id: str) -> None:
        """Stop a running node cleanly."""
        # remove node handle
        handle = self._nodes.pop(node_id, None)

        if not handle:
            raise NodeNotFoundError(node_id)

        # send shutdown sentinels to the node and its forwarding loop
        handle.in_q.put(None)
        handle.out_q.put(None)

        # wait for this node's forwarding loop to exit
        await handle.reader_task

        # wait up to 2 seconds for the node process to exit
        # request termination if it is still alive
        threshold = 2.0
        await asyncio.to_thread(handle.process.join, 2.0)
        if handle.process.is_alive():
            log.info(
                "Node '%s' took more that %.2fs, terminating.",
                node_id,
                threshold,
            )
            handle.process.terminate()

        log.info("Stopped node '%s'.", node_id)

    async def stop_all(self) -> None:
        """Stop all running nodes and cancel in-flight packets."""
        for node_id in list(self._nodes):
            await self.stop_node(node_id)
        for task in list(self._in_flight):
            task.cancel()

    async def _deliver(self, packet: Message, delay_ms: float) -> None:
        await asyncio.sleep(delay_ms / 1000.0)
        target = self._nodes.get(packet.recipient)
        if target is not None:
            await asyncio.to_thread(target.in_q.put, packet)

    async def _forward_loop(self, sender_id: str, out_q: mp.Queue) -> None:
        while True:
            packet: Message | None = await asyncio.to_thread(out_q.get)
            if packet is None:
                return

            # look up link parameters; drop the packet if no link exists
            params = self._topo.get_edge(sender_id, packet.recipient)
            if params is None:
                continue

            # apply random drop chance
            if self._rng.random() < params.packet_loss:
                log.debug(
                    "DROP: '%s' -> '%s'.",
                    sender_id,
                    packet.recipient,
                )
                continue

            # warn if the claimed sender differs from the actual node ID
            if packet.sender != sender_id:
                log.warning(
                    "Node '%s' tried to send message as '%s'.",
                    packet.sender,
                    sender_id,
                )

            verified = Message(
                sender=sender_id,
                recipient=packet.recipient,
                payload=packet.payload,
            )

            # schedule delayed delivery and track the task until completion
            task = asyncio.create_task(self._deliver(verified, params.delay_ms))
            self._in_flight.add(task)
            task.add_done_callback(self._in_flight.discard)
