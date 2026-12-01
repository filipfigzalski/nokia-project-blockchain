import asyncio
import logging
import time

from client import Client
from router import Router
from topology import Edge, Params, Topology

log = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)s\t %(name)s:\t %(message)s",
)
logging.getLogger("asyncio").setLevel(logging.WARNING)

PING_INTERVAL = 2.0
PING_TIMEOUT = 1.0


async def _listen_for_pings(
    client: Client,
    pending: dict[tuple[str, str], asyncio.Future[float]],
) -> None:
    while True:
        msg = await client.receive()
        kind, separator, sequence = msg.payload.partition(":")
        if not separator or not sequence:
            continue
        if kind == "PING":
            log.debug(
                "[%s]\t Sending pong to '%s' seq=%s",
                client.node_id,
                msg.sender,
                sequence,
            )
            await client.send(msg.sender, f"PONG:{sequence}")
        elif kind == "PONG":
            reply = pending.get((msg.sender, sequence))
            if reply is not None and not reply.done():
                reply.set_result(time.monotonic())


async def ping_node(client: Client, peers: set[str]) -> None:
    """Ping peers in rounds and report replies or timeouts."""
    pending: dict[tuple[str, str], asyncio.Future[float]] = {}

    async def ping(peer: str, sequence: str) -> None:
        key = (peer, sequence)
        reply: asyncio.Future[float] = asyncio.get_running_loop().create_future()
        pending[key] = reply
        started = time.monotonic()
        try:
            log.debug(
                "[%s]\t Sending ping to '%s' seq=%s",
                client.node_id,
                peer,
                sequence,
            )
            async with asyncio.timeout(PING_TIMEOUT):
                await client.send(peer, f"PING:{sequence}")
                received = await reply
            log.info(
                "[%s]\t PING from '%s' seq=%s after %.1f ms",
                client.node_id,
                peer,
                sequence,
                (received - started) * 1000,
            )
        except TimeoutError:
            log.warning(
                "[%s]\t PING to '%s' seq=%s timed out after %.1f s",
                client.node_id,
                peer,
                sequence,
                PING_TIMEOUT,
            )
        finally:
            pending.pop(key, None)
            if not reply.done():
                reply.cancel()

    async def pinger() -> None:
        sequence = 0
        while True:
            await asyncio.sleep(PING_INTERVAL)
            sequence += 1
            async with asyncio.TaskGroup() as group:
                for peer in sorted(peers):
                    group.create_task(ping(peer, str(sequence)))

    listener = asyncio.create_task(_listen_for_pings(client, pending))
    sender = asyncio.create_task(pinger())
    try:
        done, _ = await asyncio.wait(
            {listener, sender},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in done:
            task.result()
    finally:
        listener.cancel()
        sender.cancel()
        await asyncio.gather(listener, sender, return_exceptions=True)


async def main() -> None:

    topo = Topology(
        edges=[
            Edge("eu-1", "xx-1", Params(delay_ms=15.0, packet_loss=0.20)),
        ],
    )

    # topo = Topology(
    #     edges=[
    #         Edge("eu-1", "eu-2", Params(delay_ms=15.0, packet_loss=0.0)),
    #         Edge("eu-2", "eu-3", Params(delay_ms=20.0, packet_loss=0.0)),
    #         Edge("eu-3", "eu-1", Params(delay_ms=18.0, packet_loss=0.0)),
    #         Edge("us-1", "us-2", Params(delay_ms=12.0, packet_loss=0.0)),
    #         Edge("us-2", "us-3", Params(delay_ms=25.0, packet_loss=0.0)),
    #         Edge("us-3", "us-1", Params(delay_ms=22.0, packet_loss=0.0)),
    #         Edge("eu-1", "us-1", Params(delay_ms=110.0, packet_loss=0.01)),
    #         Edge("eu-2", "us-2", Params(delay_ms=135.0, packet_loss=0.02)),
    #         Edge("us-3", "xx-1", Params(delay_ms=250.0, packet_loss=0.15)),
    #     ],
    # )

    router = Router(topo, seed=42)
    router.start_all(ping_node)

    await asyncio.sleep(5.0)
    await router.stop_node("xx-1")

    await asyncio.sleep(4.0)
    await router.stop_all()


if __name__ == "__main__":
    asyncio.run(main())
