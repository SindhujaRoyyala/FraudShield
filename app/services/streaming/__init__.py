"""Broker creation.

Apache Kafka is the only streaming backend. There is no in-process queue and
no automatic fallback: when the broker is unreachable the application refuses
to start, so a payment can never be silently handled outside the stream.
"""
import logging

from .base import Broker, Delivery

log = logging.getLogger(__name__)

__all__ = ["Broker", "Delivery", "create_broker"]


def create_broker(config) -> Broker:
    """Connect to the configured Kafka cluster and make sure the topics exist."""
    try:
        from .kafka_broker import KafkaBroker, KafkaUnavailable
    except ImportError as exc:  # pragma: no cover - dependency is pinned in requirements.txt
        raise RuntimeError(
            "Apache Kafka is the only streaming backend, but kafka-python is not installed. "
            "Run: python -m pip install -r requirements.txt"
        ) from exc

    try:
        broker = KafkaBroker(
            config["KAFKA_BOOTSTRAP_SERVERS"],
            config["KAFKA_GROUP_ID"],
            [config["TOPIC_TRANSACTIONS"], config["TOPIC_DECISIONS"]],
        )
    except KafkaUnavailable as exc:
        raise RuntimeError(
            f"Apache Kafka is required but not reachable at {config['KAFKA_BOOTSTRAP_SERVERS']}: {exc}. "
            "Start the broker before running the app (see README, section Running)."
        ) from exc

    log.info("Streaming through Apache Kafka at %s", config["KAFKA_BOOTSTRAP_SERVERS"])
    return broker
