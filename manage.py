"""Project management commands.

    python manage.py setup        first-run: .env, database, admin, demo data, model
    python manage.py train        retrain the model on fresh synthetic data
    python manage.py create-admin create another administrator
    python manage.py reset-db     drop every table and file, then run setup again
"""
import argparse
import getpass
import secrets
import shutil
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
ENV_EXAMPLE = BASE_DIR / ".env.example"


def _write_env() -> bool:
    """Create .env from the example with freshly generated secrets."""
    if ENV_FILE.exists():
        return False
    generated = {
        "SECRET_KEY": secrets.token_hex(32),
        "ADMIN_PASSWORD": secrets.token_urlsafe(9) + "7a",
        "DEMO_PASSWORD": secrets.token_urlsafe(9) + "7a",
    }
    lines = []
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        key = line.split("=", 1)[0].strip()
        lines.append(f"{key}={generated[key]}" if key in generated else line)
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def _app():
    import os

    os.environ["RUN_STREAM_WORKER"] = "false"   # management commands never consume the stream
    from app import create_app

    # Setup/train do not publish messages, so they must work even before Kafka
    # is started; skipping streaming also avoids opening a producer connection.
    return create_app(start_streaming=False)


def setup(_args) -> None:
    import os

    created_env = _write_env()
    app = _app()
    from app.services import bootstrap, fraud_model

    with app.app_context():
        bootstrap.ensure_directories()
        admin_email = os.getenv("ADMIN_EMAIL", "admin@fraudshield.local")
        demo_email = os.getenv("DEMO_EMAIL", "customer@fraudshield.local")
        admin_password, demo_password = os.getenv("ADMIN_PASSWORD"), os.getenv("DEMO_PASSWORD")
        if not admin_password or not demo_password:
            sys.exit("ADMIN_PASSWORD and DEMO_PASSWORD must be set in .env")

        _, admin_created = bootstrap.ensure_admin(admin_email, admin_password)
        _, demo_created = bootstrap.ensure_demo_customer(demo_email, demo_password)
        personas = bootstrap.ensure_simulated_customers()
        run = fraud_model.active_run()
        if run is None:
            print(f"Training the Random Forest on {app.config['SYNTHETIC_ROWS']:,} synthetic rows …")
            run = bootstrap.train_synthetic_model()
        test = run.metrics["test"]

    print("\nFraudShield is ready.")
    print(f"  .env                 {'created with generated secrets' if created_env else 'already present'}")
    print(f"  Admin account        {admin_email}  ({'created' if admin_created else 'exists'})")
    print(f"  Demo customer        {demo_email}  ({'created' if demo_created else 'exists'})")
    print(f"  Simulated personas   {personas} created")
    print(f"  Active model         {run.version}  ·  threshold {run.threshold:.2f}")
    print(f"  Test metrics         accuracy {test['accuracy']:.4f} · F1 {test['f1']:.4f} · "
          f"PR-AUC {test['pr_auc']:.4f}  (synthetic data)")
    print("\nPasswords are in .env (ADMIN_PASSWORD, DEMO_PASSWORD).")
    print("Start the app with:  python run.py")


def train(args) -> None:
    app = _app()
    from app.services import bootstrap

    with app.app_context():
        run = bootstrap.train_synthetic_model(args.rows, args.fraud_rate)
        test = run.metrics["test"]
        print(f"Trained {run.version} in {run.training_seconds}s · threshold {run.threshold:.2f} · "
              f"accuracy {test['accuracy']:.4f} · precision {test['precision']:.4f} · "
              f"recall {test['recall']:.4f} · F1 {test['f1']:.4f} · PR-AUC {test['pr_auc']:.4f}")


def create_admin(args) -> None:
    app = _app()
    from app.services import bootstrap
    from app.utils import validators as v

    email, error = v.clean_email(args.email)
    if error:
        sys.exit(error)
    password, error = v.check_password(getpass.getpass("Password: "))
    if error:
        sys.exit(error)
    with app.app_context():
        _, created = bootstrap.ensure_admin(email, password, args.name)
    print("Administrator created." if created else "A user with that email already exists.")


def reset_db(args) -> None:
    if not args.yes:
        sys.exit("This deletes the database, models, datasets and reports. Re-run with --yes.")
    instance = BASE_DIR / "instance"
    if instance.exists():
        shutil.rmtree(instance)
    print("Instance data removed.")
    setup(args)


def main() -> None:
    parser = argparse.ArgumentParser(description="FraudShield management commands")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="first-run setup").set_defaults(func=setup)
    train_parser = commands.add_parser("train", help="retrain on synthetic data")
    train_parser.add_argument("--rows", type=int, default=None)
    train_parser.add_argument("--fraud-rate", type=float, default=None)
    train_parser.set_defaults(func=train)
    admin_parser = commands.add_parser("create-admin", help="create an administrator")
    admin_parser.add_argument("email")
    admin_parser.add_argument("--name", default="Administrator")
    admin_parser.set_defaults(func=create_admin)
    reset_parser = commands.add_parser("reset-db", help="wipe instance data and set up again")
    reset_parser.add_argument("--yes", action="store_true")
    reset_parser.set_defaults(func=reset_db)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
