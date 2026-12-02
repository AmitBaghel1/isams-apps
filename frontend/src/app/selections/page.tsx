import { SelectionScreen } from "@/components/selection-screen";

export default function SelectionsPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-balance">Subject selection</h1>
      <SelectionScreen />
    </div>
  );
}
