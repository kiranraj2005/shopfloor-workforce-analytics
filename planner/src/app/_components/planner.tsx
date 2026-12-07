"use client";

import { useState } from "react";

import { api, type RouterOutputs } from "~/trpc/react";

const SHOPS = ["Body", "Paint", "General Assembly", "Battery", "Logistics"] as const;
type Shop = (typeof SHOPS)[number];
type Decision = RouterOutputs["planner"]["request"];

const fmt = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "2-digit", month: "short", timeZone: "UTC" });

export function Planner() {
  const [shop, setShop] = useState<Shop>("Paint");
  const [week, setWeek] = useState<string>("");
  const [people, setPeople] = useState(5);
  const [decision, setDecision] = useState<Decision | null>(null);

  const utils = api.useUtils();
  const weeks = api.planner.weeks.useQuery({ shop });
  const recent = api.planner.recent.useQuery();
  const request = api.planner.request.useMutation({
    onSuccess: async (d) => {
      setDecision(d);
      await Promise.all([utils.planner.weeks.invalidate(), utils.planner.recent.invalidate()]);
    },
  });

  const selectedWeek = week || weeks.data?.find((w) => w.remaining < 0)?.weekStart || weeks.data?.[0]?.weekStart || "";

  return (
    <div className="grid gap-8 lg:grid-cols-[2fr_1fr]">
      <section>
        <div className="mb-3 flex items-center gap-3">
          <label htmlFor="shop" className="font-medium">Shop</label>
          <select
            id="shop"
            className="rounded border px-2 py-1"
            value={shop}
            onChange={(e) => {
              setShop(e.target.value as Shop);
              setWeek("");
              setDecision(null);
            }}
          >
            {SHOPS.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </div>

        {weeks.isLoading && <p>Loading forecast…</p>}
        {weeks.error && <p className="text-red-700">Could not load the forecast: {weeks.error.message}</p>}
        {weeks.data && (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-gray-600">
                <th className="py-1">Week</th>
                <th className="text-right">Forecast at work</th>
                <th className="text-right">Minimum</th>
                <th className="text-right">Approved off</th>
                <th className="text-right">Can still be off</th>
              </tr>
            </thead>
            <tbody>
              {weeks.data.map((w) => (
                <tr
                  key={w.weekStart}
                  onClick={() => setWeek(w.weekStart)}
                  className={`cursor-pointer border-b hover:bg-gray-50 ${w.weekStart === selectedWeek ? "bg-blue-50" : ""}`}
                >
                  <td className="py-1">{fmt(w.weekStart)}</td>
                  <td className="text-right">{w.forecast}</td>
                  <td className="text-right">{w.required}</td>
                  <td className="text-right">{w.alreadyApproved}</td>
                  <td className={`text-right font-semibold ${w.remaining < 0 ? "text-red-700" : w.remaining < 10 ? "text-amber-700" : "text-green-700"}`}>
                    {w.remaining < 0 ? `${w.remaining} (short)` : w.remaining}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="space-y-6">
        <form
          className="space-y-3 rounded-lg border p-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (selectedWeek) request.mutate({ shop, weekStart: selectedWeek, people });
          }}
        >
          <h2 className="text-lg font-semibold">Check a vacation request</h2>
          <p className="text-sm text-gray-600">
            {shop}, week of {selectedWeek ? fmt(selectedWeek) : "…"} (click a week in the table to change it)
          </p>
          <label className="block text-sm">
            People asking for that week off
            <input
              type="number"
              min={1}
              max={200}
              value={people}
              onChange={(e) => setPeople(Number(e.target.value))}
              className="mt-1 block w-28 rounded border px-2 py-1"
            />
          </label>
          <button
            type="submit"
            disabled={request.isPending || !selectedWeek}
            className="rounded bg-blue-700 px-4 py-2 text-white disabled:opacity-50"
          >
            {request.isPending ? "Checking…" : "Check and record"}
          </button>
          {request.error && <p className="text-sm text-red-700">{request.error.message}</p>}
          {decision && (
            <p className={`rounded p-2 text-sm ${decision.status === "approved" ? "bg-green-50 text-green-800" : "bg-red-50 text-red-800"}`}>
              {decision.message}
            </p>
          )}
        </form>

        <div>
          <h2 className="mb-2 text-lg font-semibold">Recent decisions</h2>
          {recent.data?.length === 0 && <p className="text-sm text-gray-600">None yet.</p>}
          <ul className="space-y-1 text-sm">
            {recent.data?.map((r) => (
              <li key={r.id}>
                <span className={r.status === "approved" ? "text-green-700" : "text-red-700"}>{r.status}</span>
                {" · "}
                {r.shop}, {fmt(r.weekStart.toISOString().slice(0, 10))}, {r.people} people
              </li>
            ))}
          </ul>
        </div>
      </section>
    </div>
  );
}
