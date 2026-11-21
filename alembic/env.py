import os

from sqlalchemy import create_engine, pool

from alembic import context

url = os.environ.get("ORFATE_DATABASE_URL")
if not url:
    raise RuntimeError("ORFATE_DATABASE_URL is required")

if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(connection=connection, transactional_ddl=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
