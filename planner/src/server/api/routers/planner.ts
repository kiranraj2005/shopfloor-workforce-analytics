import { TRPCError } from "@trpc/server";
import { z } from "zod";

import { createTRPCRouter, publicProcedure } from "~/server/api/trpc";
import { decide, spareCapacity } from "~/server/capacity";

export const SHOPS = ["Body", "Paint", "General Assembly", "Battery", "Logistics"] as const;

// Vacation is approved about 4 weeks ahead, so the planner uses the forecast made 4 weeks
// before each week (marts.staffing_forecast, written by analysis/staffing_forecast.py).
const LEAD_TIME_WEEKS = 4;

type ForecastRow = { weekStart: Date; forecast: number; required: number };

const shopInput = z.object({ shop: z.enum(SHOPS) });
const requestInput = z.object({
  shop: z.enum(SHOPS),
  weekStart: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "use YYYY-MM-DD"),
  people: z.number().int().min(1).max(200),
});

export const plannerRouter = createTRPCRouter({
  /** Every forecast week for one shop, with spare capacity after already approved vacation. */
  weeks: publicProcedure.input(shopInput).query(async ({ ctx, input }) => {
    const rows = await ctx.db.$queryRaw<ForecastRow[]>`
      SELECT target_week AS "weekStart", forecast::float8 AS forecast, required::float8 AS required
      FROM marts.staffing_forecast
      WHERE shop = ${input.shop} AND horizon = ${LEAD_TIME_WEEKS}
      ORDER BY target_week`;

    const approved = await ctx.db.vacationRequest.groupBy({
      by: ["weekStart"],
      where: { shop: input.shop, status: "approved" },
      _sum: { people: true },
    });
    const approvedByWeek = new Map(approved.map((a) => [a.weekStart.toISOString(), a._sum.people ?? 0]));

    return rows.map((r) => {
      const spare = spareCapacity(r.forecast, r.required);
      const alreadyApproved = approvedByWeek.get(r.weekStart.toISOString()) ?? 0;
      return {
        weekStart: r.weekStart.toISOString().slice(0, 10),
        forecast: Math.round(r.forecast),
        required: Math.round(r.required),
        alreadyApproved,
        remaining: spare - alreadyApproved,
      };
    });
  }),

  /** Check a vacation request against capacity, store the decision, and return it. */
  request: publicProcedure.input(requestInput).mutation(async ({ ctx, input }) => {
    const weekStart = new Date(`${input.weekStart}T00:00:00Z`);

    // One transaction: two requests for the same week cannot both use the last free places.
    return ctx.db.$transaction(
      async (tx) => {
        const [row] = await tx.$queryRaw<ForecastRow[]>`
          SELECT target_week AS "weekStart", forecast::float8 AS forecast, required::float8 AS required
          FROM marts.staffing_forecast
          WHERE shop = ${input.shop} AND horizon = ${LEAD_TIME_WEEKS} AND target_week = ${weekStart}::date`;
        if (!row) {
          throw new TRPCError({ code: "NOT_FOUND", message: "No forecast for that shop and week." });
        }

        const approved = await tx.vacationRequest.aggregate({
          where: { shop: input.shop, weekStart, status: "approved" },
          _sum: { people: true },
        });
        const spare = spareCapacity(row.forecast, row.required);
        const decision = decide(spare, approved._sum.people ?? 0, input.people);

        await tx.vacationRequest.create({
          data: {
            shop: input.shop,
            weekStart,
            people: input.people,
            status: decision.status,
            spareBefore: decision.remainingBefore,
          },
        });
        return decision;
      },
      { isolationLevel: "Serializable" },
    );
  }),

  /** The 10 most recent decisions, newest first. */
  recent: publicProcedure.query(({ ctx }) =>
    ctx.db.vacationRequest.findMany({ orderBy: { createdAt: "desc" }, take: 10 }),
  ),
});
