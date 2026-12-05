import { ApprovalQueue } from "@/components/approval-queue";

export default function ApprovalsPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-balance">Approval queue</h1>
      <ApprovalQueue />
    </div>
  );
}
