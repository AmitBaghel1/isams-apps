"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useDemoUser } from "@/components/demo-user";
import { screenHref, screensFor } from "@/lib/screens";
import { cn } from "@/lib/utils";

export function AppNav() {
  const pathname = usePathname();
  const { me } = useDemoUser();

  return (
    <nav aria-label="Screens" className="flex flex-col gap-1">
      {screensFor(me?.role).map((screen) => {
        const href = screenHref(screen);
        const active = pathname === href;
        return (
          <Link
            key={screen.slug}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "rounded-md px-3 py-2 text-sm transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
              active && "bg-muted font-medium",
            )}
          >
            {screen.title}
          </Link>
        );
      })}
    </nav>
  );
}
