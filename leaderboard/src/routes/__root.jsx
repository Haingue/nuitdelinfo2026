import { Outlet, Link, useRouterState } from '@tanstack/react-router'
import LeaderboardHeader from '../components/LeaderboardHeader'
import NavLink from '../components/NavLink'

const RootLayout = () => {
  return (
    <div className="min-h-screen bg-[var(--color-page-background)] text-[var(--color-foreground-primary)]">
      <LeaderboardHeader />
      <Outlet />
      <nav className="border-b border-[var(--color-border-subtle)] bg-[var(--color-component-surface)]">
        <div className="mx-auto flex max-w-5xl items-center gap-2 px-6 py-3">
          <NavLink to="/">Leaderboard</NavLink>
          <NavLink to="/rapport-top20">Rapport Top 20</NavLink>
          <NavLink to="/rescan" search={{}}>Rescan</NavLink>
        </div>
      </nav>
    </div>
  )
}

export default RootLayout