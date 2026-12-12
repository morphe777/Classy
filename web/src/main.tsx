import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import {
  createRootRoute,
  createRoute,
  createRouter,
  Navigate,
  Outlet,
  RouterProvider,
} from '@tanstack/react-router';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './styles.css';
import { AppShell } from './components/shell.tsx';
import { Failed, Loading } from './components/ui.tsx';
import { ApiError, get } from './lib/api.ts';
import type { Session } from './lib/types.ts';
import { AdminPage } from './pages/admin.tsx';
import { LoginPage, SetupPage } from './pages/auth.tsx';
import { HomePage } from './pages/home.tsx';
import { DisagreementsPage, ReviewPage } from './pages/notes.tsx';
import { RunsPage } from './pages/runs.tsx';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2,
      refetchOnWindowFocus: true,
    },
  },
});
// Session expired: back to the login page.
window.addEventListener('classy:unauthenticated', () =>
  queryClient.setQueryData(['session'], (s: Session | undefined) => (s ? { ...s, authenticated: false } : s)),
);

const useSession = () => useQuery({ queryKey: ['session'], queryFn: () => get<Session>('/session') });

function Root() {
  const s = useSession();
  if (s.isError) return <Failed error={s.error} />;
  if (!s.data) return <Loading />;
  if (s.data.setup_needed) return <SetupPage session={s.data} />;
  if (!s.data.authenticated) return <LoginPage session={s.data} />;
  return (
    <AppShell version={s.data.version}>
      <Outlet />
    </AppShell>
  );
}

// Home needs Kura: until it is set, Classy opens Administration.
function HomeRoute() {
  const s = useSession();
  return s.data?.configured ? <HomePage /> : <Navigate to="/admin" />;
}

const rootRoute = createRootRoute({ component: Root });
const route = <P extends string>(path: P, component: () => React.ReactNode) =>
  createRoute({ getParentRoute: () => rootRoute, path, component });
const routeTree = rootRoute.addChildren([
  route('/', HomeRoute),
  route('/review', ReviewPage),
  route('/disagreements', DisagreementsPage),
  route('/runs', RunsPage),
  route('/admin', AdminPage),
  route('/login', () => <Navigate to="/" />),
  route('/setup', () => <Navigate to="/" />),
]);
const router = createRouter({ routeTree, defaultNotFoundComponent: () => <Navigate to="/" /> });

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router;
  }
}

const root = document.getElementById('root');
if (root)
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </StrictMode>,
  );
