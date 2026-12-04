import { RequestForm } from "@/components/request-form";

export default function RequestsPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-balance">Change request</h1>
      <RequestForm />
    </div>
  );
}
