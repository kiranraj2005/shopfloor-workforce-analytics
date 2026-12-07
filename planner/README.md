# Vacation capacity planner

A small internal tool on top of the [staffing forecast](../README.md): before approving vacation, HR checks whether
a shop stays above minimum staffing that week. Every decision is recorded.

![Planner](docs/planner.png)

**Stack:** TypeScript, React (Next.js), tRPC, Prisma, PostgreSQL, Tailwind, Vitest. Scaffolded with
[create-t3-app](https://create.t3.gg).

## How it works

- **Database.** The planner owns one table, `planner.vacation_requests`, managed by Prisma. It reads the forecast
  from `marts.staffing_forecast` (written by the Python pipeline) with SQL and never changes analytics tables.
  `?schema=planner` in `DATABASE_URL` keeps Prisma inside its own Postgres schema.
- **API (tRPC).** `planner.weeks` returns each week's forecast, minimum staffing, vacation already approved and
  remaining capacity. `planner.request` checks a request and records the decision. `planner.recent` lists the latest
  decisions. Inputs are validated with zod, and types flow from the database to the UI without hand-written API types.
- **Decision rule** (`src/server/capacity.ts`, unit-tested): spare capacity = forecast − minimum, rounded down; a
  request is approved if it fits into the spare capacity left after earlier approvals. The check and the insert run in
  one serializable transaction, so two requests cannot both take the last free places.
- **Lead time.** It uses the forecast made 4 weeks before each week, about when vacation gets approved.

## Run it

Needs the analytics pipeline to have run first (it creates `marts.staffing_forecast`), and Node.js 20 or newer.

```bash
cd planner
cp .env.example .env
npm install            # also generates the Prisma client
npx prisma db push     # creates planner.vacation_requests
npm test               # unit tests for the decision rule
npm run typecheck
npm run dev            # http://localhost:3000
```
