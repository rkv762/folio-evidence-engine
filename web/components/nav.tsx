"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";
import { Button } from "@/components/ui/button";
import { cn } from "cn";

const VIEWS = [
  { href: "/operations", label: "Operations" },
  { href: "/research", label: "Research" },
  { href: "/review", label: "Review" },
  { href: "/engineering", label: "Engineering" },
];

// T062: design-system pass over the placeholder nav — active-view highlighting (so an evaluator
// always knows which of the four views they're on), a sign-out control (every view requires a
// session per FR-036, but nothing let you end one), and a layout that wraps instead of overflowing
// on a narrow viewport.
export function Nav() {
  const pathname = usePathname();
  const router = useRouter();

  async function handleSignOut() {
    const supabase = createClient();
    await supabase.auth.signOut();
    router.push("/login");
    router.refresh();
  }

  return (
    <nav className="flex flex-wrap items-center gap-1 border-b px-4 py-3">
      <span className="mr-4 shrink-0 text-sm font-semibold">Folio Evidence Engine</span>
      <div className="flex flex-wrap items-center gap-1">
        {VIEWS.map((v) => {
          const active = pathname?.startsWith(v.href);
          return (
            <Link
              key={v.href}
              href={v.href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "rounded px-3 py-1.5 text-sm transition-colors",
                active
                  ? "bg-muted font-medium text-foreground"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              {v.label}
            </Link>
          );
        })}
      </div>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="ml-auto"
        onClick={handleSignOut}
      >
        Sign out
      </Button>
    </nav>
  );
}
