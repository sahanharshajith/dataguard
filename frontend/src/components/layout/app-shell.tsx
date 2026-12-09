"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Bell,
  CheckCircle2,
  Database,
  LayoutDashboard,
  Menu,
  Settings,
  ShieldCheck,
  Workflow,
} from "lucide-react";

import { ThemeToggle } from "@/components/theme-toggle";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { api, isAbortError } from "@/lib/api";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/datasets", label: "Datasets", icon: Database },
  { href: "/pipelines", label: "Pipelines", icon: Workflow },
  { href: "/quality", label: "Quality Issues", icon: CheckCircle2 },
  { href: "/alerts", label: "Alerts", icon: Bell },
  { href: "/config", label: "Configuration", icon: Settings },
] as const;

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();

  return (
    <nav className="flex flex-col gap-1 px-3 py-2">
      {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
        const active =
          href === "/" ? pathname === "/" : pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-primary text-primary-foreground shadow-sm"
                : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
            )}
          >
            <Icon className="h-4 w-4 shrink-0" />
            <span>{label}</span>
          </Link>
        );
      })}
    </nav>
  );
}

function BrandHeader() {
  return (
    <div className="flex h-16 items-center gap-2.5 px-4">
      <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-sm">
        <ShieldCheck className="h-5 w-5" />
      </div>
      <div className="flex flex-col">
        <span className="text-sm font-semibold tracking-tight">DataGuard</span>
        <span className="text-xs text-muted-foreground">
          Quality &amp; Observability
        </span>
      </div>
    </div>
  );
}

function CurrentPageTitle() {
  const pathname = usePathname();
  const currentNav =
    NAV_ITEMS.find((item) =>
      item.href === "/" ? pathname === "/" : pathname.startsWith(item.href),
    ) ?? NAV_ITEMS[0];
  return (
    <h1 className="text-base font-semibold tracking-tight">
      {currentNav.label}
    </h1>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const [apiOnline, setApiOnline] = React.useState<boolean | null>(null);

  React.useEffect(() => {
    const controller = new AbortController();
    api
      .health(controller.signal)
      .then(() => setApiOnline(true))
      .catch((err) => {
        if (!isAbortError(err)) setApiOnline(false);
      });
    return () => controller.abort();
  }, []);

  return (
    <div className="flex min-h-screen w-full bg-muted/30">
      {/* Desktop sidebar (fixed height, stays pinned while page content scrolls) */}
      <aside className="hidden w-64 shrink-0 border-r bg-card text-card-foreground md:sticky md:top-0 md:flex md:h-screen md:flex-col md:overflow-y-auto">
        <BrandHeader />
        <Separator />
        <div className="flex-1 py-2">
          <React.Suspense fallback={null}>
            <NavLinks />
          </React.Suspense>
        </div>
        <Separator />
        <div className="p-4 text-xs text-muted-foreground">
          RAW &rarr; STAGING &rarr; ANALYTICS
        </div>
      </aside>

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b bg-card/80 px-4 text-card-foreground backdrop-blur md:px-6">
          <div className="flex items-center gap-3">
            <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
              <SheetTrigger
                aria-label="Open navigation"
                className={cn(
                  buttonVariants({ variant: "outline", size: "icon" }),
                  "md:hidden",
                )}
              >
                <Menu className="h-4 w-4" />
              </SheetTrigger>
              <SheetContent side="left" className="w-64 p-0">
                <SheetHeader className="sr-only">
                  <SheetTitle>DataGuard Navigation</SheetTitle>
                </SheetHeader>
                <BrandHeader />
                <Separator />
                <React.Suspense fallback={null}>
                  <NavLinks onNavigate={() => setMobileOpen(false)} />
                </React.Suspense>
              </SheetContent>
            </Sheet>
            <React.Suspense fallback={<span className="text-base font-semibold">DataGuard</span>}>
              <CurrentPageTitle />
            </React.Suspense>
          </div>

          <div className="flex items-center gap-3">
            <Badge
              variant={
                apiOnline === true
                  ? "secondary"
                  : apiOnline === false
                    ? "destructive"
                    : "outline"
              }
              className="gap-1.5 font-normal"
            >
              <span
                className={cn(
                  "h-2 w-2 rounded-full",
                  apiOnline === true
                    ? "bg-emerald-500"
                    : apiOnline === false
                      ? "bg-red-500"
                      : "bg-muted-foreground",
                )}
              />
              {apiOnline === true
                ? "API Online"
                : apiOnline === false
                  ? "API Offline"
                  : "Checking API"}
            </Badge>
            <ThemeToggle />
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6">{children}</main>
      </div>
    </div>
  );
}
