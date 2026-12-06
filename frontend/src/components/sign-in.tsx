"use client";

import type { Session } from "@supabase/supabase-js";
import { useEffect, useState } from "react";

import { Loading } from "@/components/load-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { supabase } from "@/lib/supabase";

/** Deploy 1: on the live site, nothing shows until you sign in. Without Supabase settings
 * (localhost, CI) it shows the app straight away. */
export function SignInGate({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null | undefined>(undefined);

  useEffect(() => {
    if (!supabase) return;
    supabase.auth.getSession().then(({ data }) => setSession(data.session));
    const { data } = supabase.auth.onAuthStateChange((_event, s) => setSession(s));
    return () => data.subscription.unsubscribe();
  }, []);

  if (!supabase) return children;
  if (session === undefined) {
    return (
      <main className="p-6">
        <Loading what="your sign-in" />
      </main>
    );
  }
  return session ? children : <SignInForm />;
}

function SignInForm() {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supabase) return;
    setBusy(true);
    setError(null);
    try {
      const { error } = sent
        ? await supabase.auth.verifyOtp({ email, token: code.trim(), type: "email" })
        : // Only people already added in Supabase get a code; no one can sign themselves up.
          await supabase.auth.signInWithOtp({ email, options: { shouldCreateUser: false } });
      if (error?.code === "otp_disabled") {
        // Supabase's own wording ("Signups not allowed for otp") means: not on the list.
        setError("That email isn’t on the sign-in list. Ask the timetabler to add you.");
      } else if (error) setError(error.message);
      else if (!sent) setSent(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main id="main" className="flex flex-1 items-center justify-center p-6">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>Timetable Change Checker</CardTitle>
          <CardDescription>
            {sent ? `We emailed a code to ${email}.` : "Sign in with your school email."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="flex flex-col gap-3">
            {sent ? (
              <>
                <Label htmlFor="code">Code from the email</Label>
                <Input
                  id="code"
                  name="code"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  required
                />
              </>
            ) : (
              <>
                <Label htmlFor="email">Email</Label>
                <Input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  spellCheck={false}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </>
            )}
            <Button type="submit" disabled={busy}>
              {busy ? "Please wait…" : sent ? "Sign in" : "Email me a code"}
            </Button>
            {sent && (
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  setSent(false);
                  setCode("");
                  setError(null);
                }}
              >
                Use another email
              </Button>
            )}
            <p className="text-sm text-destructive" role="alert">
              {error}
            </p>
          </form>
        </CardContent>
      </Card>
    </main>
  );
}

/** The signed-in email and Sign out, in the header. Nothing without sign-in. */
export function SignOut() {
  const [email, setEmail] = useState<string | null>(null);

  useEffect(() => {
    supabase?.auth.getSession().then(({ data }) => setEmail(data.session?.user.email ?? null));
  }, []);

  if (!supabase || !email) return null;
  return (
    <div className="flex items-center gap-2">
      <span className="text-xs text-muted-foreground">{email}</span>
      <Button variant="ghost" size="sm" onClick={() => supabase?.auth.signOut()}>
        Sign out
      </Button>
    </div>
  );
}
