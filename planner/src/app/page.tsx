import { Planner } from "~/app/_components/planner";

export default function Home() {
  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      <h1 className="text-3xl font-bold">Vacation capacity planner</h1>
      <p className="mt-2 mb-8 max-w-3xl text-gray-700">
        Before approving vacation, check whether the shop stays above minimum staffing that week. Capacity comes
        from the 8-week staffing forecast (made 4 weeks ahead). Fictional plant, synthetic data, 2025 replayed.
      </p>
      <Planner />
    </main>
  );
}
