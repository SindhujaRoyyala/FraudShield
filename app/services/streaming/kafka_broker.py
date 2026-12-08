"""Apache Kafka broker (kafka-python client)."""
import json
import logging
import socket
import threading
from collections import defaultdict

from kafka import KafkaAdminClient, KafkaConsumer, KafkaProducer, TopicPartition
from kafka.admin import NewTopic
from kafka.errors import KafkaError, TopicAlreadyExistsError

from .base import Broker, Delivery, Handler

log = logging.getLogger(__name__)


class KafkaUnavailable(RuntimeError):
    """The configured Kafka cluster could not be reached."""


def _reachable(bootstrap_servers: str, timeout: float = 1.5) -> bool:
    """Cheap TCP probe so a missing broker fails in ~1 s instead of a client timeout."""
    for server in bootstrap_servers.split(","):
        entry = server.strip()
        if not entry:
            continue
        if ":" in entry:
            host, _, port = entry.rpartition(":")
        else:
            host, port = entry, "9092"
        try:
            with socket.create_connection((host or "localhost", int(port or 9092)), timeout=timeout):
                return True
        except (OSError, ValueError):
            continue
    return False


class KafkaBroker(Broker):
    name = "kafka"

    def __init__(self, bootstrap_servers: str, group_id: str, topics: list[str]):
        self.bootstrap = bootstrap_servers
        self.group_id = group_id
        self._consumed: dict[str, int] = defaultdict(int)
        self._consumer_topics: set[str] = set()
        self._stop = threading.Event()
        if not _reachable(bootstrap_servers):
            raise KafkaUnavailable(f"Nothing is listening at {bootstrap_servers}")
        try:
            self._producer = KafkaProducer(
                bootstrap_servers=bootstrap_servers,
                key_serializer=lambda k: k.encode("utf-8"),
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                acks="all",
                retries=3,
                request_timeout_ms=5000,
                max_block_ms=5000,
            )
            self._ensure_topics(topics)
        except (KafkaError, OSError, ValueError) as exc:
            raise KafkaUnavailable(f"Kafka at {bootstrap_servers} is unreachable: {exc}") from exc
        self._topics = topics

    def _ensure_topics(self, topics):
        admin = KafkaAdminClient(bootstrap_servers=self.bootstrap, request_timeout_ms=5000)
        try:
            existing = set(admin.list_topics())
            new = [NewTopic(t, num_partitions=1, replication_factor=1) for t in topics if t not in existing]
            if new:
                admin.create_topics(new)
        except TopicAlreadyExistsError:
            pass
        finally:
            admin.close()

    def publish(self, topic, key, value):
        metadata = self._producer.send(topic, key=key, value=value).get(timeout=5)
        return Delivery(self.name, topic, metadata.partition, metadata.offset)

    def start_consumer(self, topic, handler: Handler):
        self._consumer_topics.add(topic)
        thread = threading.Thread(
            target=self._consume, args=(topic, handler), name=f"kafka-consumer-{topic}", daemon=True
        )
        thread.start()

    def _consume(self, topic, handler):
        consumer = KafkaConsumer(
            topic,
            bootstrap_servers=self.bootstrap,
            group_id=self.group_id,
            auto_offset_reset="earliest",
            enable_auto_commit=True,
        )
        log.info("Kafka consumer subscribed to %s (group %s)", topic, self.group_id)
        try:
            while not self._stop.is_set():
                try:
                    batches = consumer.poll(timeout_ms=500)
                except KafkaError:
                    log.exception("Kafka poll failed on %s", topic)
                    self._stop.wait(1.0)
                    continue
                for records in batches.values():
                    for record in records:
                        try:
                            payload = json.loads(record.value.decode("utf-8"))
                            handler(payload)
                        except Exception:  # one bad message must not stop the stream
                            log.exception("Handler failed for %s@%s", topic, record.offset)
                        finally:
                            self._consumed[topic] += 1
        finally:
            consumer.close()

    def health(self):
        info = {"backend": self.name, "bootstrap": self.bootstrap, "group_id": self.group_id,
                "connected": False, "topics": []}
        try:
            probe = KafkaConsumer(bootstrap_servers=self.bootstrap, request_timeout_ms=4000)
            try:
                for topic in self._topics:
                    partitions = probe.partitions_for_topic(topic) or set()
                    ends = (
                        probe.end_offsets([TopicPartition(topic, p) for p in partitions])
                        if partitions else {}
                    )
                    info["topics"].append(
                        {"name": topic, "partitions": len(partitions),
                         "published": sum(ends.values()),
                         "consumed": self._consumed[topic] if topic in self._consumer_topics else None,
                         "lag": None}
                    )
                info["connected"] = True
            finally:
                probe.close()
        except KafkaError as exc:
            info["error"] = str(exc)
        return info

    def close(self):
        self._stop.set()
        self._producer.close(timeout=2)
