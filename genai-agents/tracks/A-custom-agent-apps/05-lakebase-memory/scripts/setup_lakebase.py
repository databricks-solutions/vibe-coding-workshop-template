# Databricks notebook source
"""Setup Lakebase memory tables for a GenAI agent.

Run as a Databricks notebook or locally with appropriate Lakebase access.
Customize the Lakebase endpoint path and embedding endpoint for your project.
Lakebase is Autoscaling-only: the endpoint path is
projects/<project>/branches/<branch>/endpoints/<endpoint>.
"""

# COMMAND ----------

# Parameters — set these for your project
dbutils.widgets.text("lakebase_endpoint", "projects/my-agent/branches/production/endpoints/primary")
dbutils.widgets.text("agent_name", "my-agent")

lakebase_endpoint = dbutils.widgets.get("lakebase_endpoint")
agent_name = dbutils.widgets.get("agent_name")

# COMMAND ----------

# Option A: Using the agents.memory helpers (if available in your template)
# These are provided by some Databricks app-templates.
try:
    from agents.memory import ShortTermMemory, LongTermMemory

    print("Setting up short-term memory (CheckpointSaver)...")
    short_term = ShortTermMemory(autoscaling_endpoint=lakebase_endpoint)
    short_term.setup()
    print("Short-term memory tables created")

    print("Setting up long-term memory (DatabricksStore)...")
    long_term = LongTermMemory(
        autoscaling_endpoint=lakebase_endpoint,
        embedding_endpoint="databricks-gte-large-en",
        embedding_dims=1024,
    )
    long_term.setup()
    print("Long-term memory tables created")

except ImportError:
    print("agents.memory not available — using direct SQL setup instead")

    # Option B: Direct SQL setup for standard Lakebase tables
    # Adapt this to your schema requirements.
    from databricks.sdk import WorkspaceClient

    w = WorkspaceClient()
    # Lakebase Autoscaling: credentials are generated for the endpoint path;
    # connect to the endpoint host as the current Databricks identity.
    host = w.postgres.get_endpoint(name=lakebase_endpoint).status.hosts.host
    cred = w.postgres.generate_database_credential(endpoint=lakebase_endpoint)
    user = w.current_user.me().user_name

    # Connect and create tables
    try:
        import asyncpg
        import asyncio

        async def setup_tables():
            conn = await asyncpg.connect(
                host=host,
                port=5432,
                user=user,
                password=cred.token,
                database="databricks_postgres",
                ssl="require",
            )
            try:
                await conn.execute("""
                    CREATE SCHEMA IF NOT EXISTS app;

                    CREATE TABLE IF NOT EXISTS app.checkpoints (
                        thread_id TEXT NOT NULL,
                        checkpoint_id TEXT NOT NULL,
                        parent_checkpoint_id TEXT,
                        type TEXT,
                        checkpoint JSONB NOT NULL,
                        metadata JSONB DEFAULT '{}',
                        created_at TIMESTAMPTZ DEFAULT NOW(),
                        PRIMARY KEY (thread_id, checkpoint_id)
                    );

                    CREATE TABLE IF NOT EXISTS app.checkpoint_writes (
                        thread_id TEXT NOT NULL,
                        checkpoint_ns TEXT NOT NULL DEFAULT '',
                        checkpoint_id TEXT NOT NULL,
                        task_id TEXT NOT NULL,
                        idx INTEGER NOT NULL,
                        channel TEXT NOT NULL,
                        type TEXT,
                        blob BYTEA,
                        PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
                    );

                    CREATE TABLE IF NOT EXISTS app.store (
                        prefix TEXT NOT NULL,
                        key TEXT NOT NULL,
                        value JSONB NOT NULL,
                        created_at TIMESTAMPTZ DEFAULT NOW(),
                        updated_at TIMESTAMPTZ DEFAULT NOW(),
                        PRIMARY KEY (prefix, key)
                    );
                """)
                print("Lakebase tables created via direct SQL")
            finally:
                await conn.close()

        asyncio.run(setup_tables())

    except ImportError:
        print("asyncpg not installed. Install with: uv pip install asyncpg")
        print("Then re-run this notebook.")

# COMMAND ----------

print("\n" + "=" * 60)
print("Lakebase memory setup complete!")
print("=" * 60)
print(f"Lakebase endpoint: {lakebase_endpoint}")
print(f"Agent: {agent_name}")
