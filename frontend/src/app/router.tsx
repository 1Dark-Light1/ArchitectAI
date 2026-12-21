import { createBrowserRouter } from 'react-router-dom'
import { AppShell } from './AppShell'
import { GuestRoute, ProtectedRoute } from '@/features/auth/ProtectedRoute'
import { LoginPage } from '@/features/auth/LoginPage'
import { RegisterPage } from '@/features/auth/RegisterPage'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { DesignSystemPage } from '@/features/design-system/DesignSystemPage'
import { KnowledgeBasePage } from '@/features/knowledge/KnowledgeBasePage'
import { NotFoundPage } from '@/features/NotFoundPage'
import { ProjectsPage } from '@/features/projects/ProjectsPage'
import { ProjectDetailPage } from '@/features/projects/ProjectDetailPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { WorkflowPage } from '@/features/workflow/WorkflowPage'
import { WorkflowRunPage } from '@/features/workflow/WorkflowRunPage'

export const router = createBrowserRouter([
  {
    element: <GuestRoute />,
    children: [
      { path: '/login', element: <LoginPage /> },
      { path: '/register', element: <RegisterPage /> },
    ],
  },
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <AppShell />,
        children: [
          { path: '/', element: <DashboardPage /> },
          { path: '/projects', element: <ProjectsPage /> },
          { path: '/projects/:projectId', element: <ProjectDetailPage /> },
          { path: '/workflow', element: <WorkflowPage /> },
          { path: '/workflow/:runId', element: <WorkflowRunPage /> },
          // React Flow and Recharts load only when these pages are opened.
          {
            path: '/architecture',
            lazy: async () => ({
              Component: (await import('@/features/architecture/ArchitecturePage')).ArchitecturePage,
            }),
          },
          {
            path: '/statistics',
            lazy: async () => ({
              Component: (await import('@/features/statistics/StatisticsPage')).StatisticsPage,
            }),
          },
          { path: '/knowledge', element: <KnowledgeBasePage /> },
          { path: '/settings', element: <SettingsPage /> },
          { path: '/design-system', element: <DesignSystemPage /> },
        ],
      },
    ],
  },
  { path: '*', element: <NotFoundPage /> },
])
