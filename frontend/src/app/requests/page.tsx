import { ScreenPlaceholder } from "@/components/screen-placeholder";
import { screenBySlug } from "@/lib/screens";

export default function RequestsPage() {
  return <ScreenPlaceholder screen={screenBySlug("requests")} />;
}
