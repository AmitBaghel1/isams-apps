"use client";

import { useRouter } from "next/navigation";
import { createContext, useContext, useState } from "react";

import { useDemoUser } from "@/components/demo-user";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { DemoScenario } from "@/lib/api";

type ScenarioState = {
  scenario: DemoScenario | null;
  start: (s: DemoScenario) => void;
  clear: () => void;
};

const ScenarioContext = createContext<ScenarioState>({
  scenario: null,
  start: () => {},
  clear: () => {},
});

export function useScenario() {
  return useContext(ScenarioContext);
}

/** The running demo scenario: switches the demo user, opens its screen, keeps its card up.
 * Held in the layout, so it survives navigation but not a page reload. */
export function ScenarioProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { choose } = useDemoUser();
  const [scenario, setScenario] = useState<DemoScenario | null>(null);

  const start = async (s: DemoScenario) => {
    setScenario(s);
    await choose(s.user);
    router.push(`/${s.screen}`);
  };

  const clear = () => {
    setScenario(null);
  };

  return <ScenarioContext value={{ scenario, start, clear }}>{children}</ScenarioContext>;
}

/** "What to click" for the running scenario, shown above every screen until closed. */
export function ScenarioCard() {
  const router = useRouter();
  const { choose } = useDemoUser();
  const { scenario, clear } = useScenario();
  if (!scenario) return null;

  const back = async () => {
    clear();
    await choose("timetabler");
    router.push("/");
  };

  return (
    <Card className="mb-6 border-primary/40 bg-primary/5" role="region" aria-label="Demo scenario">
      <CardHeader>
        <CardTitle>
          Scenario {scenario.n}: {scenario.title}
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <ol className="list-decimal space-y-1 pl-5">
          {scenario.steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
        <p>
          <span className="font-medium">Expect:</span> {scenario.expect}
        </p>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={back}>
            Back to the dashboard
          </Button>
          <Button variant="ghost" size="sm" onClick={clear}>
            Close
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
