"use client";

import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  ApiError,
  type Explanation,
  type ParseResult,
  type Report,
  type TimetableChange,
  explainReport,
  getHealth,
  parseRequest,
} from "@/lib/api";

/** True when the API has a Gemini key. Without one, the LLM controls stay hidden. */
function useLlm() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    getHealth()
      .then((h) => setOn(h.llm))
      .catch(() => setOn(false));
  }, []);
  return on;
}

function message(e: unknown) {
  return e instanceof ApiError || e instanceof Error ? e.message : "Something went wrong";
}

/** "Describe it in words": the parsed change fills the form, for the user to check. */
export function DescribeChange({ onChange }: { onChange: (c: TimetableChange) => Promise<void> }) {
  const llm = useLlm();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ParseResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!llm) return null;

  async function run(input: string) {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const found = await parseRequest(input);
      setResult(found);
      if (found.kind === "change") await onChange(found.change);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor="rq-words">Describe it in words</Label>
      <textarea
        id="rq-words"
        name="rq-words"
        autoComplete="off"
        className="min-h-16 rounded-md border bg-transparent px-3 py-2 text-sm"
        maxLength={500}
        placeholder="e.g. Move my Week B Monday P2 chemistry to a free lab…"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <Button className="w-fit" disabled={!text.trim() || busy} onClick={() => run(text)}>
        {busy ? "Reading…" : "Fill the form"}
      </Button>
      <div aria-live="polite" className="text-sm">
        {result?.kind === "change" && (
          <p className="text-muted-foreground">Form filled in: check it, then submit.</p>
        )}
        {result?.kind === "question" && (
          <div className="flex flex-col gap-2">
            <p>{result.question}</p>
            <div className="flex flex-wrap gap-2">
              {result.candidates.map((c) => (
                <Button
                  key={`${c.set} ${c.period}`}
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    const next = `${text} (${c.set} at ${c.period})`;
                    setText(next);
                    run(next);
                  }}
                >
                  {c.set} at {c.period}
                </Button>
              ))}
            </div>
          </div>
        )}
        {error && <p className="text-destructive">{error}</p>}
      </div>
    </div>
  );
}

/** "Explain": the report in two or three plain sentences. */
export function ExplainReport({ report }: { report: Report }) {
  const llm = useLlm();
  const [found, setFound] = useState<{ for: Report; text: Explanation | string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (!llm) return null;
  const shown = found?.for === report ? found.text : null; // a new report clears it

  async function run() {
    setBusy(true);
    try {
      setFound({ for: report, text: await explainReport(report) });
    } catch (e) {
      setFound({ for: report, text: message(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-2 text-sm" aria-live="polite">
      <Button variant="outline" size="sm" className="w-fit" disabled={busy} onClick={run}>
        {busy ? "Explaining…" : "Explain"}
      </Button>
      {typeof shown === "string" && <p className="text-destructive">{shown}</p>}
      {shown && typeof shown !== "string" && (
        <p>
          {shown.text}
          {shown.source === "rules" && (
            <span className="text-muted-foreground"> (from the rule messages)</span>
          )}
        </p>
      )}
    </div>
  );
}
