import { Link, useRouterState } from "@tanstack/react-router"

const NavLink = ({ to, children }) => {
  const pathname = useRouterState({ select: (s) => s.location.pathname })
  const isActive = pathname === to
  return (
    <Link
      to={to}
      className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
        isActive
          ? 'bg-[var(--color-fill-primary-muted)] text-[var(--color-foreground-primary-on-neutral-default)]'
          : 'text-[var(--color-foreground-secondary)] hover:bg-[var(--color-component-surface-subtle)] hover:text-[var(--color-foreground-primary)]'
      }`}
      aria-current={isActive ? 'page' : undefined}
    >
      {children}
    </Link>
  )
}
export default NavLink
