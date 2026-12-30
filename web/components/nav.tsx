import Link from "next/link";

const VIEWS = [
  { href: "/operations", label: "Operations" },
  { href: "/research", label: "Research" },
  { href: "/review", label: "Review" },
  { href: "/engineering", label: "Engineering" },
];

// T062 (not done here) replaces this with a real design-system pass — this is placeholder nav
// only, enough to move between the four views while they're scaffolded.
export function Nav() {
  return (
    <nav className="flex items-center gap-1 border-b px-4 py-3">
      <span className="mr-4 text-sm font-semibold">Folio Evidence Engine</span>
      {VIEWS.map((v) => (
        <Link
          key={v.href}
          href={v.href}
          className="rounded px-3 py-1.5 text-sm text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          {v.label}
        </Link>
      ))}
    </nav>
  );
}
