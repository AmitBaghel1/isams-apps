import { ScreenPlaceholder } from "@/components/screen-placeholder";
import { screenBySlug } from "@/lib/screens";

export default function DashboardPage() {
  return <ScreenPlaceholder screen={screenBySlug("")} />;
}
