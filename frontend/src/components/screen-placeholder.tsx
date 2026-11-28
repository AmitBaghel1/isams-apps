import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { Screen } from "@/lib/screens";

export function ScreenPlaceholder({ screen }: { screen: Screen }) {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-balance">{screen.title}</h1>
      <Card>
        <CardHeader>
          <CardTitle>Coming on day {screen.ticketDay}</CardTitle>
          <CardDescription>{screen.summary}</CardDescription>
        </CardHeader>
      </Card>
    </div>
  );
}
