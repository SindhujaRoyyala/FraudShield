def register_blueprints(app) -> None:
    from .admin import bp as admin_bp
    from .api_admin import bp as api_admin_bp
    from .api_customer import bp as api_customer_bp
    from .auth import bp as auth_bp
    from .customer import bp as customer_bp
    from .main import bp as main_bp

    for blueprint in (main_bp, auth_bp, customer_bp, admin_bp, api_customer_bp, api_admin_bp):
        app.register_blueprint(blueprint)
