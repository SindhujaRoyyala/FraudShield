"""Start the FraudShield web application."""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    # The reloader would start a second stream consumer, so it stays off.
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5000")),
            debug=False, threaded=True)
