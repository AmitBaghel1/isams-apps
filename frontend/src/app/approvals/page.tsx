import { ScreenPlaceholder } from "@/components/screen-placeholder";
import { screenBySlug } from "@/lib/screens";

export default function ApprovalsPage() {
  return <ScreenPlaceholder screen={screenBySlug("approvals")} />;
}
