import type { ReactNode } from "react";

// This used to fade and lift every block as it scrolled in. The site now has one
// orchestrated motion (the home page's run strip, on request), so scattered entrance
// animations are gone: Reveal is a plain wrapper, kept so pages need no churn.
// `delay` is accepted and ignored for the same reason.
export function Reveal({
  children,
  className,
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
}) {
  return <div className={className}>{children}</div>;
}
