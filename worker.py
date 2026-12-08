"""Standalone fraud-detection consumer.

Use with Apache Kafka when the consumer should run outside the web process:

    RUN_STREAM_WORKER=false  python run.py      # web only (publishes)
    python worker.py                            # consumes, scores, decides
"""
import os
import time

os.environ["RUN_STREAM_WORKER"] = "true"

from app import create_app  # noqa: E402

app = create_app()

if __name__ == "__main__":
    broker = app.extensions["broker"]
    print(f"FraudShield worker consuming {app.config['TOPIC_TRANSACTIONS']} via {broker.name}. "
          "Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        app.extensions["stream_stop"].set()
        broker.close()
