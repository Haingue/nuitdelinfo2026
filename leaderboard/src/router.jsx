import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'
import RootLayout from './routes/__root.jsx'
import LeaderboardPage from './routes/index.jsx'
import RapportTop20Page from './routes/rapport-top20.jsx'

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

const routeTree = rootRoute.addChildren([indexRoute, rapportTop20Route])

export const router = createRouter({
  routeTree,
  basepath: import.meta.env.BASE_URL.replace(/\/$/, ''),
})
