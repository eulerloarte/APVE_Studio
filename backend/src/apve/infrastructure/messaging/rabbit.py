import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

import aio_pika
import httpx
from aio_pika import DeliveryMode, ExchangeType, Message
from aio_pika.abc import (
    AbstractChannel,
    AbstractExchange,
    AbstractIncomingMessage,
    AbstractRobustConnection,
)
from aio_pika.exceptions import AMQPException
from pamqp.commands import Basic

from apve.shared_kernel.contracts import MessageEnvelope

COMMANDS = "apve.commands"
EVENTS = "apve.events"
RESULTS = "apve.production.results"
RESULTS_KEY = "production.job-result.v1"
DEAD_LETTERS = "apve.dead-letter"
_MAX_MESSAGE_BYTES = 256 * 1024

type MessageHandler = Callable[[MessageEnvelope], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class BrokerTopology:
    queues: set[str]
    bindings: set[tuple[str, str, str]]
    consumers: dict[str, set[str]]


async def inspect_topology(amqp_url: str, management_url: str | None) -> BrokerTopology:
    amqp = urlsplit(amqp_url)
    vhost = quote(unquote(amqp.path[1:]) or "/", safe="")
    secure = amqp.scheme == "amqps"
    host = f"[{amqp.hostname}]" if amqp.hostname and ":" in amqp.hostname else amqp.hostname
    default_url = f"https://{host}:15671" if secure else f"http://{host}:15672"
    base = (management_url or default_url).rstrip("/")
    auth = (unquote(amqp.username or "guest"), unquote(amqp.password or "guest"))
    async with (
        asyncio.timeout(4),
        httpx.AsyncClient(auth=auth, timeout=3, trust_env=False) as client,
    ):
        queue_result, binding_result, consumer_result = await asyncio.gather(
            *(
                client.get(f"{base}/api/{item}/{vhost}")
                for item in ("queues", "bindings", "consumers")
            )
        )
        queues = {item["name"] for item in queue_result.raise_for_status().json()}
        bindings = {
            (item["source"], item["destination"], item["routing_key"])
            for item in binding_result.raise_for_status().json()
            if item["destination_type"] == "queue"
        }
        consumers: dict[str, set[str]] = {}
        for item in consumer_result.raise_for_status().json():
            if item.get("active", True):
                consumers.setdefault(item["queue"]["name"], set()).add(item["consumer_tag"])
        return BrokerTopology(queues, bindings, consumers)


class RabbitBroker:
    def __init__(
        self,
        connection: AbstractRobustConnection,
        channel: AbstractChannel,
        commands: AbstractExchange,
        events: AbstractExchange,
        dead_letters: AbstractExchange,
    ) -> None:
        self.connection = connection
        self.channel = channel
        self.commands = commands
        self.events = events
        self.dead_letters = dead_letters

    @classmethod
    async def connect(cls, url: str, *, prefetch: int = 1) -> "RabbitBroker":
        connection = await aio_pika.connect_robust(url, timeout=10)
        try:
            channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
            await channel.set_qos(prefetch_count=prefetch)
            commands = await channel.declare_exchange(COMMANDS, ExchangeType.TOPIC, durable=True)
            events = await channel.declare_exchange(EVENTS, ExchangeType.TOPIC, durable=True)
            dead_letters = await channel.declare_exchange(
                DEAD_LETTERS, ExchangeType.TOPIC, durable=True
            )
            return cls(connection, channel, commands, events, dead_letters)
        except BaseException:
            await connection.close()
            raise

    async def close(self) -> None:
        await self.connection.close()

    async def _publish(
        self, exchange: AbstractExchange, routing_key: str, body: dict[str, object]
    ) -> None:
        message = MessageEnvelope.model_validate(body)
        encoded = json.dumps(message.wire(), ensure_ascii=False, allow_nan=False).encode()
        if len(encoded) > _MAX_MESSAGE_BYTES:
            raise ValueError("Message exceeds the APVE broker envelope size")
        try:
            confirmation = await exchange.publish(
                Message(
                    encoded,
                    content_type="application/json",
                    delivery_mode=DeliveryMode.PERSISTENT,
                    message_id=message.message_id,
                    correlation_id=message.correlation_id,
                    type=message.message_type,
                ),
                routing_key=routing_key,
                mandatory=True,
                timeout=10,
            )
        except AMQPException as error:
            raise RuntimeError("RabbitMQ did not confirm the publish") from error
        if not isinstance(confirmation, Basic.Ack):
            raise RuntimeError("RabbitMQ did not acknowledge the publish")

    async def publish_command(self, routing_key: str, body: dict[str, object]) -> None:
        await self._publish(self.commands, routing_key, body)

    async def publish_result(self, result: MessageEnvelope) -> None:
        await self._publish(self.events, RESULTS_KEY, result.wire())

    async def _consume(
        self,
        exchange: AbstractExchange,
        name: str,
        routing_key: str,
        expected_type: str,
        handle: MessageHandler,
        consumer_tag: str | None = None,
    ) -> None:
        dead_queue = await self.channel.declare_queue(f"{name}.dead", durable=True)
        await dead_queue.bind(self.dead_letters, f"{name}.dead")
        queue = await self.channel.declare_queue(
            name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": DEAD_LETTERS,
                "x-dead-letter-routing-key": f"{name}.dead",
            },
        )
        await queue.bind(exchange, routing_key)

        async def consume(raw: AbstractIncomingMessage) -> None:
            try:
                if len(raw.body) > _MAX_MESSAGE_BYTES:
                    raise ValueError("Message exceeds the APVE broker envelope size")
                envelope = MessageEnvelope.model_validate_json(raw.body)
                if envelope.message_type != expected_type:
                    raise ValueError("Unexpected message type on the APVE queue")
                await handle(envelope)
            except ValueError:
                await raw.reject(requeue=False)
            except (ConnectionError, OSError, RuntimeError, TimeoutError):
                await raw.nack(requeue=not raw.redelivered)
            else:
                await raw.ack()

        await queue.consume(consume, no_ack=False, consumer_tag=consumer_tag)

    async def consume_results(self, handle: MessageHandler) -> None:
        await self._consume(self.events, RESULTS, RESULTS_KEY, "production.job-result", handle)

    async def consume_jobs(
        self, kind: str, handle: MessageHandler, *, worker_id: str | None = None
    ) -> None:
        await self._consume(
            self.commands,
            f"apve.{kind}",
            f"{kind}.v1",
            "production.job",
            handle,
            consumer_tag=f"{worker_id}:{kind}" if worker_id else None,
        )
