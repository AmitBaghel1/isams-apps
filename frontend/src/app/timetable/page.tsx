import { TimetableViewer } from "@/components/timetable-viewer";

export default function TimetablePage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-balance">Timetable</h1>
      <TimetableViewer />
    </div>
  );
}
