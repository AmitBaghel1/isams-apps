import { Suspense } from "react";

import { PlacementScreen } from "@/components/placement-screen";

type Params = Promise<{ [key: string]: string | string[] | undefined }>;

export default function PlacementPage({ searchParams }: { searchParams: Params }) {
  return (
    <Suspense>
      <Placement searchParams={searchParams} />
    </Suspense>
  );
}

async function Placement({ searchParams }: { searchParams: Params }) {
  const { student } = await searchParams;
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-balance">
        {student ? "Find sets" : "New-student placement"}
      </h1>
      <PlacementScreen student={typeof student === "string" ? student : undefined} />
    </div>
  );
}
