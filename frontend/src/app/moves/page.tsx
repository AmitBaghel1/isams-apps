import { MoveScreen } from "@/components/move-screen";

export default function MovesPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-balance">Student moves</h1>
      <MoveScreen />
    </div>
  );
}
