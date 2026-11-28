import { ScreenPlaceholder } from "@/components/screen-placeholder";
import { screenBySlug } from "@/lib/screens";

export default function SeatsPage() {
  return <ScreenPlaceholder screen={screenBySlug("seats")} />;
}
