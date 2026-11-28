import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { TeamsPage } from '@/features/teams/TeamsPage'
import { ProjectsPage } from '@/features/projects/ProjectsPage'
import { TasksPage } from '@/features/tasks/TasksPage'
import { MessagesPage } from '@/features/messages/MessagesPage'
import { MeetingsPage } from '@/features/meetings/MeetingsPage'
import { DocumentsPage } from '@/features/documents/DocumentsPage'
import { CopilotPage } from '@/features/copilot/CopilotPage'
import { LoginPage } from '@/features/auth/LoginPage'
import { RegisterPage } from '@/features/auth/RegisterPage'
import { GuestOnly, RequireAuth } from '@/features/auth/AuthRoutes'
import { RequireNoOrganization, RequireOrganization } from '@/features/auth/AuthRoutes'
import { OrganizationOnboardingPage } from '@/features/organizations/OrganizationOnboardingPage'
import { OrganizationSettingsPage } from '@/features/organizations/OrganizationSettingsPage'

export default function App() {
  return <Routes>
    <Route path="/login" element={<GuestOnly><LoginPage /></GuestOnly>} />
    <Route path="/register" element={<GuestOnly><RegisterPage /></GuestOnly>} />
    <Route path="/onboarding" element={<RequireAuth><RequireNoOrganization><OrganizationOnboardingPage /></RequireNoOrganization></RequireAuth>} />
    <Route path="/accept-invitation" element={<RequireAuth><OrganizationOnboardingPage invitationOnly /></RequireAuth>} />
    <Route element={<RequireAuth><RequireOrganization><AppShell /></RequireOrganization></RequireAuth>}>
      <Route path="/" element={<DashboardPage />} />
      <Route path="/teams" element={<TeamsPage />} />
      <Route path="/projects" element={<ProjectsPage />} />
      <Route path="/tasks" element={<TasksPage />} />
      <Route path="/messages" element={<MessagesPage />} />
      <Route path="/meetings" element={<MeetingsPage />} />
      <Route path="/documents" element={<DocumentsPage />} />
      <Route path="/ai-copilot" element={<CopilotPage />} />
      <Route path="/organization-settings" element={<OrganizationSettingsPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Route>
  </Routes>
}
