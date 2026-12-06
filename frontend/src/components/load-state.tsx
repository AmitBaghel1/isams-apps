import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

/** Shared loading and error states, so every screen says the same thing. */
export function Loading({ what }: { what: string }) {
  return (
    <p className="text-sm text-muted-foreground" role="status">
      Loading {what}…
    </p>
  );
}

export function LoadError({ what, error }: { what: string; error?: unknown }) {
  const detail = error instanceof Error ? error.message : null;
  return (
    <Alert variant="destructive" role="alert">
      <AlertTitle>Couldn’t load {what}</AlertTitle>
      <AlertDescription>
        {detail ? `${detail}. ` : ""}Check that the API is running, then reload the page.
      </AlertDescription>
    </Alert>
  );
}
