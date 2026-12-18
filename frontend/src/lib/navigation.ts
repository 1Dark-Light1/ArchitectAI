import {
  BarChart3,
  FolderKanban,
  LayoutDashboard,
  LibraryBig,
  Network,
  Settings,
  Workflow,
  type LucideIcon,
} from 'lucide-react'

export type NavItem = {
  to: string
  label: string
  icon: LucideIcon
}

export type NavGroup = {
  label: string
  items: NavItem[]
}

export const navGroups: NavGroup[] = [
  {
    label: 'Workspace',
    items: [
      { to: '/', label: 'Dashboard', icon: LayoutDashboard },
      { to: '/projects', label: 'Projects', icon: FolderKanban },
      { to: '/workflow', label: 'AI Workflow', icon: Workflow },
      { to: '/architecture', label: 'Architecture', icon: Network },
    ],
  },
  {
    label: 'Insights',
    items: [{ to: '/statistics', label: 'Statistics', icon: BarChart3 }],
  },
  {
    label: 'Knowledge',
    items: [{ to: '/knowledge', label: 'Knowledge Base', icon: LibraryBig }],
  },
  {
    label: 'Account',
    items: [{ to: '/settings', label: 'Settings', icon: Settings }],
  },
]

export const navItems: NavItem[] = navGroups.flatMap((group) => group.items)
