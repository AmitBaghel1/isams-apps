import { SeatBoard } from "@/components/seat-board";

export default function SeatsPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-balance">Seat board</h1>
      <SeatBoard />
    </div>
  );
}
