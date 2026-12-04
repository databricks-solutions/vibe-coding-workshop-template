# Lakebase Plugin

**Upstream docs (always check for latest):** https://databricks.github.io/appkit/docs/plugins/lakebase
Also consult the live AppKit docs: `npx @databricks/appkit docs "lakebase"`
The information below may be outdated. Prefer upstream when available.

> **Client routing:** commands below are for the **IDE/CLI** path. On **Genie Code**: add packages to `package.json` instead of `npm install` (platform installs server-side on deploy); run `databricks …` via `runDatabricksCli` and **omit `--profile`** (a targetless `bundle deploy` needs `--target dev`); both phases of the two-phase setup run from the **same project page**. `npx … docs` → WebFetch the docs site. See the routing table in [`../SKILL.md`](../SKILL.md) and `skills/genie-code-environment`.

PostgreSQL connection pool for Databricks Lakebase Autoscaling with automatic OAuth token refresh.

**Capabilities:** Standard `pg.Pool`, automatic OAuth token refresh (1-hour tokens, 2-minute buffer), token caching, OpenTelemetry instrumentation.

## Adding to an Existing AppKit Project

### 1. Install the Package

```bash
npm install @databricks/lakebase
```

> **Client note — Genie Code:** skip the local `npm install` — add `"@databricks/lakebase"` to `package.json` `dependencies` (match the version of your installed `@databricks/appkit`). The platform installs it **server-side** during the deploy build; there is no local `node_modules` on Genie Code.

### 2. Register the Plugin

In `server/server.ts`:

```typescript
import { createApp, lakebase, server } from "@databricks/appkit";

await createApp({
  plugins: [server(), lakebase()],
});
```

### 3. Declare Bundle Resources in `databricks.yml`

This is a **two-phase process** because the database resource ID only exists after the project is created and must be read back from the platform.

#### Pre-Check: Does the Lakebase project already exist?

```bash
databricks postgres get-project projects/$APP_NAME --profile $PROFILE --output json 2>&1
```

- **If the command succeeds** (project exists): Skip the `postgres_projects` declaration below. The project was created by a prior deploy or manual creation. Proceed directly to Phase 2 (discover database ID, add `app.resources.postgres`). Note "Project already exists — skipping postgres_projects" in `.vibecoding-state.md`.
- **If the command fails** with "not found": Proceed normally with Phase 1 below.

#### Phase 1: Declare the project (first deploy creates it)

Declare the `postgres_projects` resource only. The platform **automatically creates** a default `production` branch with a `primary` endpoint when the project is provisioned — do NOT declare `postgres_branches` or `postgres_endpoints` for these defaults, or Terraform will fail with `branch already exists`.

```yaml
resources:
  postgres_projects:
    my_db:
      project_id: <project-name>
      display_name: '<display-name>'
      pg_version: 17
      default_endpoint_settings:
        autoscaling_limit_min_cu: 0.5
        autoscaling_limit_max_cu: 2.0
        suspend_timeout_duration: "300s"
```

> **Only declare `postgres_branches` / `postgres_endpoints` for additional non-default branches.** The default `production` branch and `primary` endpoint are auto-created with the project. Declaring them causes Terraform conflicts: `Error: failed to create postgres_branch — branch already exists; branch_name:"production"`.

> **Keep `postgres_projects` during Phase 2.** After Phase 1 creates the project, Terraform state tracks the resource. The Phase 2 redeploy is idempotent — Terraform sees no diff and skips the resource. Do NOT remove `postgres_projects` between Phase 1 and Phase 2; removing a Terraform-tracked resource from config may trigger a destroy.
>
> **Re-running the workshop?** If the project exists from a **prior workshop run or manual CLI creation** (i.e., the current bundle's Terraform state does NOT track it), you have two options:
> 1. Delete the existing project first (`databricks postgres delete-project projects/$APP_NAME --profile $PROFILE`), then proceed normally with Phase 1.
> 2. Remove `postgres_projects` from `databricks.yml` and skip directly to Phase 2. This is safe because Terraform has no state for the resource — removing it from config is a no-op.
>
> **How to tell:** If `databricks bundle deploy` fails with `"project already exists"`, the project was created outside the current bundle's Terraform state. Use option 1 or 2 above.

Requires Databricks CLI v0.287.0+. Reference: [DABs postgres_project docs](https://docs.databricks.com/aws/en/dev-tools/bundles/resources#postgres_project)

#### Phase 2: Bind the app resource (after project exists)

After the first deploy creates the project, retrieve the database resource ID and add the `app.resources.postgres` binding to `databricks.yml`. **Keep `postgres_projects` in the file** — Terraform state tracks it from Phase 1:

```bash
DB_ID=$(databricks postgres list-databases projects/$APP_NAME/branches/production \
  --profile $PROFILE --output json | jq -r '.[0].name | split("/") | last')
echo "Database ID: $DB_ID"
```

Then add the `postgres` resource binding to your app definition in `databricks.yml`:

```yaml
resources:
  apps:
    app:
      name: "${var.app_name}"
      source_code_path: ./
      resources:
        - name: "postgres"
          postgres:
            branch: "projects/${var.app_name}/branches/production"
            database: "projects/${var.app_name}/branches/production/databases/<DB_ID>"
            permission: "CAN_CONNECT_AND_CREATE"
```

Replace `<DB_ID>` with the database resource ID returned by `databricks postgres list-databases projects/<p>/branches/<b>` (the last path segment of its `name`). It may be a name like `databricks-postgres` or a generated `db-…` id — read it back, don't guess. It is not the same value as `PGDATABASE`, which is the Postgres database name (`databricks_postgres`, from the database's `status.postgres_database`).

Redeploy after adding the binding:

```bash
databricks apps deploy --profile $PROFILE
```

> **Why two phases?** `valueFrom: postgres` in `app.yaml` resolves against the **app's resource list** (`app.resources`), not the bundle's top-level resources (`postgres_projects`). Without `app.resources.postgres`, the platform cannot inject `LAKEBASE_ENDPOINT` and the app falls back to mock data silently. Top-level bundle resources create infrastructure; `app.resources` creates the binding. These are separate concerns.

> **`bundle deploy` is destructive for resources.** `databricks apps deploy` calls `bundle deploy` internally, which reconciles the app's resource list against `databricks.yml`. Resources attached via REST API or `databricks apps update` that are not declared in `databricks.yml` are **silently removed** on every deploy.

### `app.resources.postgres` Schema Reference (Lakebase Autoscaling)

The `app.resources.postgres` schema:

| Field | Type | Description |
|-------|------|-------------|
| `name` | string | Must be `"postgres"` to match `valueFrom: postgres` in `app.yaml` |
| `postgres.branch` | string | Full branch path: `projects/{project_id}/branches/{branch_id}` |
| `postgres.database` | string | Full database path: `projects/{project_id}/branches/{branch_id}/databases/{db_id}` |
| `postgres.permission` | string | `CAN_CONNECT_AND_CREATE` (lets SP create schemas/tables) |

The `database` field takes the **database resource ID** returned by `databricks postgres list-databases projects/<p>/branches/<b>` (the last path segment of its `name`). It may be a name like `databricks-postgres` or a generated `db-…` id — read it back, don't guess. Keep it distinct from `PGDATABASE`, which is the Postgres database name (`databricks_postgres`). Retrieve the ID via:

```bash
databricks postgres list-databases projects/$APP_NAME/branches/production \
  --profile $PROFILE --output json | jq -r '.[0].name | split("/") | last'
```

> **The `postgres:` block belongs under `app.resources` only.** Do not declare a top-level bundle resource with `branch:` / `database:` / `permission:` fields. The top-level Lakebase resource is `postgres_projects` (plus `postgres_branches` / `postgres_endpoints` for non-default branches).

> **Lakebase Provisioned is retired; Lakebase is Autoscaling-only.** If you see `database_instance`, the app resource key `database`, `w.database`, or `databricks database` in old material, migrate to the `postgres` equivalents (`postgres_projects`, app resource `postgres`, `w.postgres`, `databricks postgres`).

> **SNAPSHOT-path counterpart (Genie Code / `w.apps.deploy(mode=SNAPSHOT)`).** The `app.resources.postgres` block above is applied by `bundle deploy`. On the SDK SNAPSHOT app-deploy path a `databricks.yml` app-`resources` block is **inert** — SNAPSHOT copies source, it does not apply the Terraform spine. Bind the same resource over REST/SDK **before** the plugin-bearing deploy instead (an unbound app carrying `valueFrom: postgres` boots `CRASHED`):
>
> ```
> PATCH /api/2.0/apps/{app_name}
> {"resources":[{"name":"postgres","postgres":{
>   "branch":"projects/{project_id}/branches/production",
>   "database":"projects/{project_id}/branches/production/databases/{db_id}",
>   "permission":"CAN_CONNECT_AND_CREATE"}}]}
> ```
>
> or the SDK equivalent `w.apps.update(app_name, App(resources=[AppResource(name="postgres", postgres=AppResourcePostgres(branch=..., database=..., permission=AppResourcePostgresPostgresPermission.CAN_CONNECT_AND_CREATE))]))` — field names verified against databricks-sdk `service.apps` (`AppResourcePostgres` = `{branch, database, permission}`, wrapped as `AppResource{name, postgres}`; the only permission enum is `CAN_CONNECT_AND_CREATE`). Read `{db_id}` back from `databricks postgres list-databases … --output json` (last path segment of `.name`) — never hand-construct it. For a **read-only** app over synced/pre-existing tables the DB-level resource permission still uses `CAN_CONNECT_AND_CREATE` (the only enum); scope the actual reads with SELECT-only schema grants.

### 4. Configure Environment Variables

**For deployment** — add to `app.yaml`:

With bundle resources declared in `databricks.yml`, the platform auto-injects `PGHOST`, `PGDATABASE`, `PGSSLMODE`, `PGUSER`, `PGPORT`, and `PGAPPNAME`. Only `LAKEBASE_ENDPOINT` needs to be configured:

```yaml
env:
  - name: LAKEBASE_ENDPOINT
    valueFrom: postgres
  - name: DB_SCHEMA
    value: '<user-scoped schema name>'
```

`DB_SCHEMA` is an app-specific variable (not auto-injected) used to scope database objects. Derive it from the app name (hyphens to underscores).

Do NOT set `PGUSER` or `PGPASSWORD` — the plugin handles OAuth token rotation automatically.

Reference: [AppKit Lakebase docs - Environment variables](https://databricks.github.io/appkit/docs/plugins/lakebase#environment-variables)

**For local development** — add to `.env`:

```env
LAKEBASE_ENDPOINT=projects/<project>/branches/production/endpoints/primary
PGHOST=<your-lakebase-host>
PGPORT=5432
PGDATABASE=databricks_postgres
PGSSLMODE=require
DB_SCHEMA=<user-scoped schema name>
```

Local dev requires explicit PG variables because `valueFrom` only resolves on the platform. Before the first deploy, local dev uses mock fallback data. After the first deploy, retrieve the host from the endpoint:

```bash
databricks postgres list-endpoints projects/<project-name>/branches/production --output json | jq -r '.[0].status.hosts.host'
```

<details>
<summary>Fallback: Static env vars (when bundle resources are unavailable)</summary>

If you cannot declare bundle resources in `databricks.yml`, set all PG variables explicitly in `app.yaml`:

```yaml
env:
  - name: LAKEBASE_ENDPOINT
    value: 'projects/<project-id>/branches/production/endpoints/primary'
  - name: PGHOST
    value: '<endpoint-hostname>'
  - name: PGPORT
    value: '5432'
  - name: PGDATABASE
    value: 'databricks_postgres'
  - name: PGSSLMODE
    value: 'require'
  - name: NODE_ENV
    value: 'production'
  - name: DB_SCHEMA
    value: '<user-scoped schema name>'
```

This requires a pre-existing Lakebase project (created via CLI or UI) and manual SP permission grants. See the Troubleshooting section under Database Permissions.

</details>

### 5. Using the Pool

Use a schema name scoped to the user or app (e.g., `jane_d_booking_app`) to avoid collisions when multiple apps share a database. Avoid generic names like `app` or `public`. Pass the schema as a `DB_SCHEMA` environment variable.

```typescript
const AppKit = await createApp({
  plugins: [server(), lakebase()],
});

const DB_SCHEMA = process.env.DB_SCHEMA || "app";

await AppKit.lakebase.query(`CREATE SCHEMA IF NOT EXISTS ${DB_SCHEMA}`);

await AppKit.lakebase.query(`CREATE TABLE IF NOT EXISTS ${DB_SCHEMA}.orders (
  id SERIAL PRIMARY KEY,
  user_id VARCHAR(255) NOT NULL,
  amount DECIMAL(10, 2) NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)`);

const result = await AppKit.lakebase.query(
  `SELECT * FROM ${DB_SCHEMA}.orders WHERE user_id = $1`,
  [userId],
);

// Raw pg.Pool for ORMs or advanced usage
const pool = AppKit.lakebase.pool;

// ORM-ready config objects
const ormConfig = AppKit.lakebase.getOrmConfig();
const pgConfig = AppKit.lakebase.getPgConfig();
```

## Data Architecture: Analytics vs CRUD

When an app uses both `analytics()` and `lakebase()` plugins, decide which data goes where:

- **Analytics / Reporting (read-only aggregations):** SQL Warehouse via `useAnalyticsQuery("queryKey", params)` — revenue trends, user counts, status breakdowns
- **Transactional / CRUD (data users create/update/delete):** Lakebase via `fetch('/api/...')` or custom `useLakebaseData()` hook — bookings, reviews, user profiles, orders

**Rule of thumb:** If the UI has a "Create", "Edit", or "Delete" button for the data, it belongs in Lakebase. If it is a read-only chart or dashboard metric, it stays on the SQL warehouse.

AppKit chart components (`BarChart`, `AreaChart`, `DonutChart`, `DataTable`) that use the `queryKey` prop are bound to the analytics plugin. Only convert pages that fetch data manually (via `fetch()`) to Lakebase API calls.

## Pool Configuration

```typescript
await createApp({
  plugins: [
    lakebase({
      pool: {
        max: 10,                       // default: 10
        connectionTimeoutMillis: 5000, // default: 10000
        idleTimeoutMillis: 30000,      // default: 30000
      },
    }),
  ],
});
```

## Database Permissions

**With bundle resources (recommended):** The Service Principal is automatically granted `CONNECT_AND_CREATE` permission via the resource binding. This lets the SP connect and create new objects. No manual SQL grants are needed.

**Troubleshooting:** If the SP encounters permission errors despite bundle resources being declared, verify that `postgres_project`/`postgres_branch`/`postgres_endpoint` are present in `databricks.yml` and that `databricks apps deploy` (not `databricks bundle deploy` alone) was used. If using the static env vars fallback (no bundle resources), grant the SP a role manually:

```bash
SP_ID=$(databricks apps get $APP_NAME --output json --profile $PROFILE | jq -r '.service_principal_id')
databricks postgres create-role \
  projects/<project>/branches/production/endpoints/primary \
  --json "{\"role_name\": \"$SP_ID\", \"role_type\": \"SERVICE_PRINCIPAL\"}" \
  --profile $PROFILE
```

Reference: [AppKit Lakebase docs - Database Permissions](https://databricks.github.io/appkit/docs/plugins/lakebase#database-permissions)

### Local Development

1. **Deploy the app first** — the Service Principal creates schemas/tables on first deploy. Deploying first matters because `databricks_superuser` grants DML access (read/write) but NOT DDL (create schema/table).
2. **Grant `databricks_superuser` via the Lakebase UI (recommended):**
   - Open the Lakebase Autoscaling UI > your project's Branch Overview page
   - Click **Add role** (or **Edit role** if your OAuth role already exists)
   - Select your Databricks identity and check the **`databricks_superuser`** system role
   - Reference: [AppKit Lakebase docs - Local development](https://databricks.github.io/appkit/docs/plugins/lakebase#local-development)
3. **Run locally** — your Databricks email is used for OAuth authentication.

**Alternative: Fine-grained SQL grants.** If you need schema-level control instead of superuser, use the SQL grant script in the [upstream docs](https://databricks.github.io/appkit/docs/plugins/lakebase#fine-grained-permissions). Deploy first so the SP initializes objects.

## Gotchas

For the complete list of Lakebase runtime gotchas (DECIMAL coercion, DATE handling,
seed idempotency, Express import restrictions, and more), **you MUST read the Gotchas
table in `apps_lakebase/skills/05-appkit-lakebase-wiring/SKILL.md`** when building
CRUD routes or wiring the frontend.

The one gotcha specific to plugin setup (not wiring):
- **Endpoint hostnames change when endpoints are recreated.** After deploy, fetch the current
  host via `databricks postgres list-endpoints ... | jq -r '.[0].status.hosts.host'`
  for your `.env` file.

## Generating Credentials for CLI/Script Access

Lakebase uses OAuth token authentication — not traditional PostgreSQL username/password credentials. When connecting via `psql`, `node-pg` scripts, or any ad-hoc tool outside the AppKit plugin:

- The **username** is the caller's Databricks email (for users) or SP client ID (for service principals)
- The **password** is a short-lived JWT token from `generate-database-credential` (expires in ~1 hour)
- The AppKit lakebase plugin handles this transparently; manual credentials are only needed for ad-hoc scripts

```bash
# The endpoint path is a REQUIRED positional argument
ENDPOINT="projects/<project>/branches/production/endpoints/primary"
CREDS=$(databricks postgres generate-database-credential "$ENDPOINT" \
  --profile $PROFILE --output json)

# Username is your Databricks email, NOT from the creds response
export PGUSER="$(databricks current-user me --output json --profile $PROFILE | jq -r '.userName')"
# Password is the .token field, NOT .username/.password (those fields don't exist)
export PGPASSWORD=$(echo "$CREDS" | jq -r '.token')
```

**Tip:** [Postgres password authentication](https://docs.databricks.com/aws/en/oltp/projects/authentication#overview) is a simpler alternative that avoids OAuth complexity for ad-hoc access. Set up a password in the Branch Overview page of the Lakebase UI.

## Registering the Lakebase Database in Unity Catalog (Optional)

To browse or query Lakebase tables from Unity Catalog (Catalog Explorer, SQL on serverless compute), register the Postgres database as a UC catalog. On Lakebase Autoscaling this is done with `databricks postgres create-catalog`:

```bash
databricks postgres create-catalog <catalog_id> \
  --json '{"spec":{"postgres_database":"databricks_postgres","branch":"projects/<project_id>/branches/production"}}' \
  --profile $PROFILE
```

- `<catalog_id>` becomes the catalog name in Unity Catalog (resource name `catalogs/<catalog_id>`).
- `postgres_database` is the Postgres database **name** (`status.postgres_database`, e.g. `databricks_postgres`) — not the database resource ID used in `app.resources.postgres`.
- `branch` is the full branch path.

Verify, and remove when no longer needed (removal drops only the UC catalog; the Postgres database and its tables stay in the branch):

```bash
databricks postgres get-catalog catalogs/<catalog_id> --profile $PROFILE      # returns the catalog with status.postgres_database and status.branch
databricks postgres delete-catalog catalogs/<catalog_id> --profile $PROFILE
```

**Bundle alternative [Beta]:** declare a `postgres_catalogs` resource in `databricks.yml` with `catalog_id`, `postgres_database`, and `branch`:

```yaml
resources:
  postgres_catalogs:
    my_db_catalog:
      catalog_id: <catalog_id>
      postgres_database: databricks_postgres
      branch: "projects/<project_id>/branches/production"
```

Notes:
- The registered catalog is **read-only**; writes still go through Postgres (the AppKit plugin).
- The caller needs **`CREATE CATALOG` on the metastore**. Without it the request fails with `Principal '<name>' does not have CREATE CATALOG on Metastore '<metastore>'` — ask a metastore admin for the grant.
- Query the catalog from **serverless compute only**.
- Reference: [Register a Lakebase database in Unity Catalog](https://docs.databricks.com/aws/en/oltp/projects/register-uc)

## Combining with Other Plugins

```typescript
import { createApp, server, lakebase, analytics } from "@databricks/appkit";

await createApp({
  plugins: [server(), lakebase(), analytics()],
});
```
