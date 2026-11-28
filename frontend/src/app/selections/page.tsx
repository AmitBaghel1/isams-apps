import { ScreenPlaceholder } from "@/components/screen-placeholder";
import { screenBySlug } from "@/lib/screens";

export default function SelectionsPage() {
  return <ScreenPlaceholder screen={screenBySlug("selections")} />;
}
