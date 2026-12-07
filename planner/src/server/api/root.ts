import { plannerRouter } from "~/server/api/routers/planner";
import { createCallerFactory, createTRPCRouter } from "~/server/api/trpc";

/**
 * The app's API. Every router in /api/routers is added here.
 */
export const appRouter = createTRPCRouter({
  planner: plannerRouter,
});

// export type definition of API
export type AppRouter = typeof appRouter;

export const createCaller = createCallerFactory(appRouter);
