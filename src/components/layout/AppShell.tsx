import { useState } from 'react'
import { Outlet } from 'react-router-dom'
import { Sidebar } from './Sidebar'
import { Topbar } from './Topbar'

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false)
  return <div className="min-h-screen bg-[#f7f8fc]">
    <Sidebar mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} />
    <div className="min-h-screen lg:pl-[258px]">
      <Topbar onMenuClick={() => setMobileOpen(true)} />
      <main className="mx-auto max-w-[1600px] px-4 pb-12 pt-7 sm:px-7 lg:px-9 lg:pt-9"><Outlet /></main>
    </div>
  </div>
}
