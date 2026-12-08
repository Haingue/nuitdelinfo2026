import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'
import RootLayout from './routes/__root.jsx'
import LeaderboardPage from './routes/index.jsx'
import RapportTop20Page from './routes/rapport-top20.jsx'
import RescanPage from './routes/rescan.jsx'

const rootRoute = createRootRoute({
  component: RootLayout,
})

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: LeaderboardPage,
})

const rapportTop20Route = createRoute({
  getParentRoute: () => rootRoute,
  path: '/rapport-top20',
  component: RapportTop20Page,
})

const rescanRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/rescan',
  validateSearch: (search) => ({
    stamp: typeof search.stamp === 'string' ? search.stamp : undefined,
  }),
  component: RescanPage,
})

const routeTree = rootRoute.addChildren([indexRoute, rapportTop20Route, rescanRoute])

export const router = createRouter({
  routeTree,
  basepath: import.meta.env.BASE_URL.replace(/\/$/, ''),
})
