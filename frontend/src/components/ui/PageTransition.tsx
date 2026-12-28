import { useEffect, type ReactNode } from "react";
import { useLocation } from "react-router-dom";

interface PageTransitionProps {
  children: ReactNode;
  className?: string;
}

/**
 * Replays a subtle fade-and-rise transition whenever the pathname changes
 * and resets scroll position to the top so every page switch feels smooth.
 */
export function PageTransition({ children, className = "" }: PageTransitionProps) {
  const { pathname } = useLocation();

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
  }, [pathname]);

  return (
    <div key={pathname} className={`page-transition ${className}`.trim()}>
      {children}
    </div>
  );
}
