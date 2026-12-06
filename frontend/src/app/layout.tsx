import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { AppNav } from "@/components/app-nav";
import { DemoUserProvider, PerUser, RoleSwitcher } from "@/components/demo-user";
import { HealthBadge } from "@/components/health-badge";
import { ScenarioCard, ScenarioProvider } from "@/components/scenario";
import { SignInGate, SignOut } from "@/components/sign-in";

import "./globals.css";

const geistSans = Geist({
  variable: "--font-sans", // shadcn's globals.css reads --font-sans
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Timetable Change Checker",
  description:
    "Checks timetable changes, set moves and subject choices before approval. Demo data only.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <SignInGate>
          <DemoUserProvider>
            <ScenarioProvider>
              <a
                href="#main"
                className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:rounded-md focus:bg-background focus:px-3 focus:py-2"
              >
                Skip to content
              </a>
              <header className="flex flex-wrap items-center justify-between gap-4 border-b px-6 py-3">
                <div className="flex items-baseline gap-3">
                  <span className="font-semibold">Timetable Change Checker</span>
                  <span className="text-xs text-muted-foreground">Demo data only</span>
                </div>
                <div className="flex flex-wrap items-center gap-4">
                  <RoleSwitcher />
                  <SignOut />
                  <HealthBadge />
                </div>
              </header>
              <div className="flex flex-1">
                <aside className="w-56 shrink-0 border-r p-3">
                  <AppNav />
                </aside>
                <main id="main" className="min-w-0 flex-1 p-6">
                  <ScenarioCard />
                  <PerUser>{children}</PerUser>
                </main>
              </div>
            </ScenarioProvider>
          </DemoUserProvider>
        </SignInGate>
      </body>
    </html>
  );
}
