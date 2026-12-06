import { Dashboard } from "@/components/dashboard";

export default function DashboardPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-balance">Dashboard</h1>
      <Dashboard />
    </div>
  );
}
