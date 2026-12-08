"""Unit tests for KafkaBroker helpers and resilience (mocked, no live broker required)."""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from kafka.errors import KafkaError

from app.services.streaming.kafka_broker import KafkaBroker, _reachable


def test_reachable_handles_missing_port_and_comma_list():
    calls = []

    class DummyConn:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def fake_connect(addr, timeout=1.5):
        calls.append(addr)
        if addr == ("goodhost", 9092):
            return DummyConn()
        raise OSError("refused")

    with patch("app.services.streaming.kafka_broker.socket.create_connection", side_effect=fake_connect):
        assert _reachable("badhost:9093, goodhost") is True
    assert calls == [("badhost", 9093), ("goodhost", 9092)]


def test_health_handles_topic_with_no_partitions():
    probe = MagicMock()
    probe.partitions_for_topic.return_value = set()

    broker = KafkaBroker.__new__(KafkaBroker)
    broker.bootstrap = "localhost:9092"
    broker.group_id = "test-group"
    broker._topics = ["bank.transactions"]
    broker._consumed = {"bank.transactions": 0}
    broker._consumer_topics = {"bank.transactions"}

    with patch("app.services.streaming.kafka_broker.KafkaConsumer", return_value=probe):
        info = broker.health()

    assert info["connected"] is True
    assert info["topics"] == [
        {"name": "bank.transactions", "partitions": 0, "published": 0, "consumed": 0, "lag": None}
    ]
    probe.end_offsets.assert_not_called()
    probe.close.assert_called_once()


def test_consume_survives_poll_error_and_bad_json():
    broker = KafkaBroker.__new__(KafkaBroker)
    broker.bootstrap = "localhost:9092"
    broker.group_id = "test-group"
    broker._consumed = {"bank.transactions": 0}
    broker._stop = MagicMock()
    broker._stop.is_set.side_effect = [False, False, True]

    bad_record = SimpleNamespace(offset=0, value=b"not-json")
    good_record = SimpleNamespace(offset=1, value=json.dumps({"reference": "FS123"}).encode("utf-8"))

    consumer = MagicMock()
    consumer.poll.side_effect = [
        KafkaError("transient"),
        {"tp": [bad_record, good_record]},
    ]
    received = []

    with patch("app.services.streaming.kafka_broker.KafkaConsumer", return_value=consumer):
        broker._consume("bank.transactions", received.append)

    assert received == [{"reference": "FS123"}]
    assert broker._consumed["bank.transactions"] == 2
    consumer.close.assert_called_once()
