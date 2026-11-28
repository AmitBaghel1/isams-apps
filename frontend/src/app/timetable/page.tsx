import { ScreenPlaceholder } from "@/components/screen-placeholder";
import { screenBySlug } from "@/lib/screens";

export default function TimetablePage() {
  return <ScreenPlaceholder screen={screenBySlug("timetable")} />;
}
