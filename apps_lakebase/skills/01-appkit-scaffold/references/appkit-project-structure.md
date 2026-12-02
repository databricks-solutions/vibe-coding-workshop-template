# AppKit Project Structure and Development Workflow

**Upstream docs (always check for latest):** https://databricks.github.io/appkit/docs/development/project-setup
Also consult the live AppKit docs: `npx @databricks/appkit docs "project setup"`
The information below may be outdated. Prefer upstream when available.

## Canonical Layout

After scaffolding with `databricks apps init`, an AppKit project has this structure:

```
my-app/
├── server/
│   ├── server.ts          # Backend entry point (AppKit createApp + plugins)
│   └── .env               # Local dev env vars (do NOT commit)
├── client/
│   ├── index.html
│   ├── vite.config.ts
│   └── src/
│       ├── main.tsx
│       ├── App.tsx         # Main React component (start here)
│       └── appKitTypes.d.ts  # Auto-generated query types
├── config/
│   └── queries/
│       └── *.sql           # SQL query files (key = filename without .sql)
├── tests/
│   └── smoke.spec.ts      # Smoke test (update selectors for your app)
├── app.yaml                # Databricks Apps deployment config
├── package.json
├── tsconfig.json
└── databricks.yml          # Bundle config (auto-generated)
```

## Key Files to Modify

| Task | File |
|------|------|
| Build UI | `client/src/App.tsx` |
| Add SQL query | `config/queries/<name>.sql` |
| Add backend plugin | `server/server.ts` |
| Add API endpoint | `server/server.ts` (tRPC or Express extend) |
| Fix smoke test | `tests/smoke.spec.ts` |

## package.json Scripts

```json
{
  "scripts": {
    "dev": "NODE_ENV=development tsx watch server/server.ts",
    "build": "npm run build:server && npm run build:client",
    "build:server": "tsdown --out-dir build server/server.ts",
    "build:client": "tsc -b && vite build --config client/vite.config.ts",
    "start": "node build/index.mjs",
    "typegen": "appkit typegen",
    "lint": "oxlint",
    "typecheck": "tsc -b",
    "test": "vitest run"
  }
}
```

## Development Workflow

### 1. Start Development

```bash
cd <app-name>
npm install
npm run dev
```

The dev server starts on `http://localhost:8000` with:
- Express backend
- Vite dev middleware for the frontend (hot reload)

### 2. Development Loop (Recommended Order)

1. Create SQL files in `config/queries/`
2. Run `npm run typegen` — verify all queries show checkmarks
3. Read `client/src/appKitTypes.d.ts` to see generated types
4. Write `client/src/App.tsx` using the generated types
5. Update `tests/smoke.spec.ts` selectors for your app

**Do NOT write UI code before running typegen.** Types won't exist and you'll get compilation errors.

### 3. Build and Validate

```bash
npm run lint && npm run typecheck && npm run build && npm test
```

`databricks apps validate` is optional. `databricks apps validate` boots the AppKit server locally; for Lakebase-backed apps that can create the app schema under YOUR identity instead of the app's service principal (deploy-first rule), so only run it after the first deploy.

Use the script names in your scaffold's `package.json`. If your scaffold's test script boots a local server (e.g. Playwright with a `webServer`), run it only after the first deploy, for the same reason as `apps validate`.

### 4. Deploy

```bash
databricks apps deploy --profile <PROFILE>
```

## Server Entry Point Pattern

Minimal server with no plugins:

```typescript
import { createApp, server } from "@databricks/appkit";

await createApp({
  plugins: [server()],
});
```

With plugins:

```typescript
import { createApp, server, analytics, lakebase, genie, files } from "@databricks/appkit";

await createApp({
  plugins: [
    server(),
    analytics(),
    lakebase(),
    genie(),
    files(),
  ],
});
```

Custom Express routes (use `autoStart: false`):

```typescript
import { createApp, server } from "@databricks/appkit";

const appkit = await createApp({
  plugins: [server({ autoStart: false })],
});

appkit.server.extend((app) => {
  app.get("/custom", (_req, res) => res.json({ ok: true }));
});

await appkit.server.start();
```

## Server Plugin Defaults

- **Port:** `process.env.DATABRICKS_APP_PORT || 8000`
- **Host:** `process.env.FLASK_RUN_HOST || "0.0.0.0"`
- **Health check:** `GET /health` returns `{ "status": "ok" }`
- **Frontend (dev):** Vite middleware from `client/`
- **Frontend (prod):** Static files from `client/dist/`. `server()` auto-detects the client bundle from a project-root-relative dir — `dist`, `client/dist`, `build`, `public`, or `out` (`build/` is **NOT** reserved; the server bundle also emits to `build/index.mjs`). **Keep the scaffold's `client/vite.config.ts` (its `outDir` defaults to `client/dist`). Do NOT relocate the vite config to the project root or set `root: "client"` + `outDir: "../dist/client"` (the FastAPI/Vite convention)** — that emits `dist/client/`, which is in none of the auto-detected dirs, so the app deploys GREEN but returns `Cannot GET /`. If a non-standard `outDir` is unavoidable, pass `server({ staticPath: "<resolved-dir>" })` to match.

## Live Documentation

Always consult the official docs for the latest API details:

```bash
npx @databricks/appkit docs              # documentation index
npx @databricks/appkit docs "<query>"    # specific topic
npx @databricks/appkit docs --full       # all entries
```
