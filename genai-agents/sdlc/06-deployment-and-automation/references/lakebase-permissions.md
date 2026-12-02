# Lakebase Permissions for Deployed Apps

Complete Postgres-level permission grants required for a Databricks App
service principal to access Lakebase (Autoscaling) tables. Covers all table
families (checkpoint, store, app, Drizzle, public), a ready-to-run SQL script,
and binding Lakebase to the app.

Grounded in:
- [app-templates GRANT patterns](https://github.com/databricks/app-templates)
- `deploy.sh` in this repo

---

## 1. Why Explicit Grants Are Required

Databricks Apps use a **service principal** (SP) for all resource access.
Unlike interactive users, the SP does **not** inherit Unity Catalog table ACLs
when connecting to Lakebase via raw Postgres. You must issue explicit
Postgres `GRANT` statements for every schema and table the app reads or writes.

Without these grants, the app will encounter:
```
ERROR:  permission denied for schema app
ERROR:  permission denied for table checkpoints
```

---

## 2. Lakebase Postgres Grants

### 2.1 Identify the SP Role

The app's SP maps to a Postgres role. Resolve it from the app metadata:

```bash
SP_CLIENT_ID=$(databricks apps get "$APP_NAME" -o json \
  | python3 -c "import sys,json; d=json.load(sys.stdin); \
     print(d.get('service_principal_client_id',''))")
echo "SP role: $SP_CLIENT_ID"
```

In Lakebase, the SP is typically referenced by its client ID or mapped
username. Check the roles on your Lakebase branch for the exact role name.

### 2.2 Schema-Level Grants

```sql
-- Grant access to all schemas the app needs
GRANT USAGE ON SCHEMA app TO "<sp_role>";
GRANT USAGE ON SCHEMA drizzle TO "<sp_role>";
GRANT USAGE ON SCHEMA public TO "<sp_role>";
```

### 2.3 App Schema Tables

The `app` schema contains application-specific tables (sessions, state,
conversation history):

```sql
-- Full CRUD on all existing app tables
GRANT SELECT, INSERT, UPDATE, DELETE
  ON ALL TABLES IN SCHEMA app
  TO "<sp_role>";

-- Auto-grant on future tables created in this schema
ALTER DEFAULT PRIVILEGES IN SCHEMA app
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES
  TO "<sp_role>";
```

### 2.4 Checkpoint Tables

Checkpoint tables store agent state, memory, and conversation checkpoints:

```sql
-- Checkpoint tables (typically in app schema)
GRANT SELECT, INSERT, UPDATE, DELETE
  ON TABLE app.checkpoints TO "<sp_role>";
GRANT SELECT, INSERT, UPDATE, DELETE
  ON TABLE app.checkpoint_blobs TO "<sp_role>";
GRANT SELECT, INSERT, UPDATE, DELETE
  ON TABLE app.checkpoint_writes TO "<sp_role>";
```

### 2.5 Store Tables

Store tables hold persistent key-value data for the agent:

```sql
-- Store tables (if using LangGraph-style stores)
GRANT SELECT, INSERT, UPDATE, DELETE
  ON TABLE app.store TO "<sp_role>";
```

### 2.6 Drizzle Schema

If using Drizzle ORM for schema management:

```sql
-- Drizzle migration tracking
GRANT USAGE ON SCHEMA drizzle TO "<sp_role>";
GRANT SELECT, INSERT, UPDATE, DELETE
  ON ALL TABLES IN SCHEMA drizzle
  TO "<sp_role>";

ALTER DEFAULT PRIVILEGES IN SCHEMA drizzle
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES
  TO "<sp_role>";
```

### 2.7 Public Schema

The `public` schema may contain shared tables or views:

```sql
-- Public schema access
GRANT USAGE ON SCHEMA public TO "<sp_role>";
GRANT SELECT, INSERT, UPDATE, DELETE
  ON ALL TABLES IN SCHEMA public
  TO "<sp_role>";

ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES
  TO "<sp_role>";
```

### 2.8 Sequence Grants

If tables use auto-increment columns (serial/identity):

```sql
-- Sequence access for auto-increment columns
GRANT USAGE ON ALL SEQUENCES IN SCHEMA app TO "<sp_role>";
GRANT USAGE ON ALL SEQUENCES IN SCHEMA drizzle TO "<sp_role>";
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO "<sp_role>";

ALTER DEFAULT PRIVILEGES IN SCHEMA app
  GRANT USAGE ON SEQUENCES TO "<sp_role>";
ALTER DEFAULT PRIVILEGES IN SCHEMA drizzle
  GRANT USAGE ON SEQUENCES TO "<sp_role>";
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE ON SEQUENCES TO "<sp_role>";
```

---

## 3. Complete Grant Script

Replace `<sp_role>` with your app's SP client ID or mapped Postgres role.

```sql
-- =============================================================
-- Lakebase Grants for Databricks App Service Principal
-- Run this against the Lakebase Postgres endpoint
-- =============================================================

-- Schema-level access
GRANT USAGE ON SCHEMA app TO "<sp_role>";
GRANT USAGE ON SCHEMA drizzle TO "<sp_role>";
GRANT USAGE ON SCHEMA public TO "<sp_role>";

-- App schema: full CRUD on all tables
GRANT SELECT, INSERT, UPDATE, DELETE
  ON ALL TABLES IN SCHEMA app TO "<sp_role>";
ALTER DEFAULT PRIVILEGES IN SCHEMA app
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "<sp_role>";

-- Drizzle schema: migration tracking
GRANT SELECT, INSERT, UPDATE, DELETE
  ON ALL TABLES IN SCHEMA drizzle TO "<sp_role>";
ALTER DEFAULT PRIVILEGES IN SCHEMA drizzle
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "<sp_role>";

-- Public schema: shared tables
GRANT SELECT, INSERT, UPDATE, DELETE
  ON ALL TABLES IN SCHEMA public TO "<sp_role>";
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "<sp_role>";

-- Sequences (for auto-increment columns)
GRANT USAGE ON ALL SEQUENCES IN SCHEMA app TO "<sp_role>";
GRANT USAGE ON ALL SEQUENCES IN SCHEMA drizzle TO "<sp_role>";
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO "<sp_role>";
ALTER DEFAULT PRIVILEGES IN SCHEMA app
  GRANT USAGE ON SEQUENCES TO "<sp_role>";
ALTER DEFAULT PRIVILEGES IN SCHEMA drizzle
  GRANT USAGE ON SEQUENCES TO "<sp_role>";
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE ON SEQUENCES TO "<sp_role>";
```

---

## 4. Binding Lakebase to the App

Lakebase is Autoscaling-only (Lakebase Provisioned is retired). If you see
`database_instance`, the app resource key `database`/`lakebase`,
`instance_name`, `w.database`, or `/api/2.0/database/*` in old material,
migrate to the `postgres` equivalents below.

### 4.1 Attaching Lakebase to an App

Lakebase Autoscaling **is** expressible in `databricks.yml`: declare the
project with `postgres_projects` and bind it to the app with the `postgres`
app resource (branch + database). See
[`plugin-lakebase.md`](../../../../apps_lakebase/skills/04-appkit-plugin-add/references/plugin-lakebase.md)
for the two-phase flow (create the project, then read the database resource ID
back from `databricks postgres list-databases`).

```yaml
resources:
  apps:
    my_agent_app:
      resources:
        - name: "postgres"
          postgres:
            branch: "projects/<project_id>/branches/production"
            database: "projects/<project_id>/branches/production/databases/<db_id>"
            permission: "CAN_CONNECT_AND_CREATE"
```

`<db_id>` is the last path segment of the database `name` returned by
`databricks postgres list-databases projects/<project_id>/branches/production`
(it may be a name like `databricks-postgres` or a generated `db-…` id).

**Outside a bundle:** use `databricks apps create-update` with
`update_mask: "resources"`. The mask replaces the whole `resources` array, so
read the app's current resources and merge the `postgres` entry in:

```bash
databricks apps create-update "$APP_NAME" --json '{
  "update_mask": "resources",
  "app": {"resources": [
    {"name": "postgres", "postgres": {
      "branch": "projects/<project_id>/branches/production",
      "database": "projects/<project_id>/branches/production/databases/<db_id>",
      "permission": "CAN_CONNECT_AND_CREATE"}}
  ]}
}'
```

Note that `databricks bundle deploy` resets the app's resource list to match
`databricks.yml`, so prefer declaring the binding in the bundle.

### 4.2 Connection Configuration

With the `postgres` resource bound, the platform injects `PGHOST`,
`PGDATABASE`, `PGUSER`, `PGPORT`, and `PGSSLMODE`. Expose the endpoint path
with `valueFrom`:

```yaml
# app.yaml
env:
  - name: LAKEBASE_ENDPOINT
    valueFrom: postgres
```

### 4.3 Credential Generation

Credentials are generated for the **endpoint** path
(`projects/<p>/branches/<b>/endpoints/<e>`) and used as the Postgres password
(they expire after 1 hour):

```python
import os
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
cred = w.postgres.generate_database_credential(
    endpoint=os.environ["LAKEBASE_ENDPOINT"],
)
password = cred.token
```

CLI equivalent: `databricks postgres generate-database-credential projects/<p>/branches/<b>/endpoints/<e>`.

---

## 5. Verifying Grants

### 5.1 Test from the App's Perspective

Connect as the SP role and verify access:

```sql
-- Check schema access
SELECT schema_name FROM information_schema.schemata;

-- Check table access
SELECT table_schema, table_name, privilege_type
FROM information_schema.table_privileges
WHERE grantee = '<sp_role>';

-- Test a read
SELECT COUNT(*) FROM app.checkpoints;

-- Test a write
INSERT INTO app.checkpoints (thread_id, checkpoint_id, data)
VALUES ('test', 'test', '{}');
DELETE FROM app.checkpoints WHERE thread_id = 'test';
```

### 5.2 Common Permission Errors

| Error | Cause | Fix |
|-------|-------|-----|
| `permission denied for schema app` | Missing `GRANT USAGE ON SCHEMA` | Run schema grant |
| `permission denied for table checkpoints` | Missing table-level grant | Run table grant |
| `permission denied for sequence` | Auto-increment without sequence grant | Run sequence grant |
| `relation "app.checkpoints" does not exist` | Table not created yet | Run schema migration first |

---

## References

- [app-templates (GitHub)](https://github.com/databricks/app-templates) — GRANT patterns
- [Lakebase documentation](https://docs.databricks.com/aws/en/oltp/projects/) — Lakebase Autoscaling projects
- [`apps-deployment-patterns.md`](apps-deployment-patterns.md) — deployment workflow
