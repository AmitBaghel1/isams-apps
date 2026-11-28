import { ScreenPlaceholder } from "@/components/screen-placeholder";
import { screenBySlug } from "@/lib/screens";

export default function MovesPage() {
  return <ScreenPlaceholder screen={screenBySlug("moves")} />;
}
