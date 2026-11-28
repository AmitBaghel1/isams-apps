import { ScreenPlaceholder } from "@/components/screen-placeholder";
import { screenBySlug } from "@/lib/screens";

export default function PlacementPage() {
  return <ScreenPlaceholder screen={screenBySlug("placement")} />;
}
