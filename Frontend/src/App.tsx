import { Component, useCallback, useEffect, useMemo, useRef, useState, type ErrorInfo, type ReactNode } from 'react'
import {
  ArrowLeft, ArrowRight, ArrowUpRight, BarChart3, Bell, BookOpen, Bot, Building2, Check, ChevronDown,
  ChevronRight, CircleHelp, FileText, Flag, Gauge, LayoutDashboard, Moon, Sun, Smile, Meh, Frown,
  Download, Eye, EyeOff, KeyRound, Languages, Lightbulb, LockKeyhole, Mail, Menu, MessageSquare, MoreHorizontal,
  Plus, RefreshCw, Search, Settings, ShieldCheck, Sparkles, Target, Upload, Users, X, Zap,
} from 'lucide-react'
import { api, RequestError, type ApiFailureNotice, type AnalysisJob, type AnalysisLifecycle, type FeedbackRecord, type MultiAgentAgent, type MultiAgentResult, type RICEScoringInput, type SavedAgentRun, type UserRole, type Workspace, type WorkspaceArtifact, type WorkspaceArtifactVersion, type WorkspaceFilters } from './api'
import { isLocale, supportedLocales, translate, type Locale, type TranslationKey } from './locales'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart,
  Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

type PageKey = 'Overview' | 'Feedback' | 'Insights' | 'Feature Requests' | 'Prioritization' | 'PRDs & User Stories' | 'AI Copilot' | 'Roadmap' | 'Reports' | 'Settings' | 'Admin' | 'Product Manager'
type RankedOpportunity = { id?: string; title?: string; score?: number; rank?: number; components?: Record<string, number>; warnings?: string[]; input_sources?: Record<string, string>; validation_status?: string }
type ScoringDraft = { reach: string; impact: string; confidence: string; effort: string; reachSource: string; impactSource: string; confidenceSource: string; effortSource: string; assumptions: string }
type WorkspaceFilterState = { product_id: string; source: string; sentiment: string; customer_segment: string; date_from: string; date_to: string }
type AppNotification = ApiFailureNotice & { id: string; read: boolean }
const EMPTY_WORKSPACE_FILTERS: WorkspaceFilterState = { product_id: '', source: '', sentiment: '', customer_segment: '', date_from: '', date_to: '' }

function workspaceFilterPayload(filters: WorkspaceFilterState): WorkspaceFilters {
  return {
    ...(filters.product_id ? { product_id: filters.product_id } : {}),
    ...(filters.source ? { source: filters.source } : {}),
    ...(filters.sentiment ? { sentiment: filters.sentiment as WorkspaceFilters['sentiment'] } : {}),
    ...(filters.customer_segment ? { customer_segment: filters.customer_segment } : {}),
    ...(filters.date_from ? { date_from: filters.date_from } : {}),
    ...(filters.date_to ? { date_to: filters.date_to } : {}),
  }
}

function hasWorkspaceFilters(filters: WorkspaceFilterState) {
  return Object.values(filters).some(Boolean)
}
type RICEInputDraft = Record<keyof Omit<RICEScoringInput, 'title'>, string>
type AnalyzedTheme = { name?: string; theme?: string; label?: string; count?: number; percentage?: number; theme_id?: string; record_ids?: string[] }

const navSections: { label: TranslationKey; items: { label: PageKey; icon: typeof LayoutDashboard }[] }[] = [
  { label: 'Understand', items: [
    { label: 'Overview', icon: LayoutDashboard }, { label: 'Feedback', icon: MessageSquare },
    { label: 'Insights', icon: Lightbulb },
  ] },
  { label: 'Decide', items: [
    { label: 'Feature Requests', icon: Target }, { label: 'Prioritization', icon: Gauge },
  ] },
  { label: 'Execute', items: [
    { label: 'PRDs & User Stories', icon: FileText }, { label: 'AI Copilot', icon: Bot },
    { label: 'Roadmap', icon: Flag }, { label: 'Reports', icon: BarChart3 },
  ] },
  { label: 'Workspace', items: [
    { label: 'Settings', icon: Settings }, { label: 'Product Manager', icon: Users },
  ] },
  { label: 'Admin', items: [{ label: 'Admin', icon: ShieldCheck }] },
]
const navItems = navSections.flatMap(section => section.items)

function loginRoleFromPath(pathname: string): UserRole {
  const path = pathname.toLowerCase().replace(/\/+$/, '')
  if (path === '/login/admin') return 'admin'
  if (path === '/login/pm') return 'analyst'
  return 'user'
}

function loginPathForRole(role: UserRole): string {
  return role === 'admin' ? '/login/admin' : role === 'analyst' ? '/login/pm' : '/login'
}

function hasPasswordResetToken(): boolean {
  return new URLSearchParams(window.location.search).has('reset_token')
}

function clearPasswordResetTokenFromUrl(): void {
  const url = new URL(window.location.href)
  url.searchParams.delete('reset_token')
  window.history.replaceState(null, '', `${url.pathname}${url.search}${url.hash}`)
}

function App() {
  const [authenticated, setAuthenticated] = useState(() => !hasPasswordResetToken() && Boolean(localStorage.getItem('nexora_access_token')))
  const [authMode, setAuthMode] = useState<AuthMode>(() => hasPasswordResetToken() ? 'reset' : 'signin')
  const [page, setPage] = useState<PageKey>('Overview')
  const [collapsed, setCollapsed] = useState(false)
  const [mobileNav, setMobileNav] = useState(false)
  const [darkMode, setDarkMode] = useState(() => localStorage.getItem('nexora_theme') === 'dark')
  const [locale, setLocale] = useState<Locale>(() => {
    const saved = localStorage.getItem('nexora_locale') ?? 'en'
    return isLocale(saved) ? saved : 'en'
  })
  const [showImport, setShowImport] = useState(false)
  const [workspaceId, setWorkspaceId] = useState(() => localStorage.getItem('nexora_workspace_id') ?? '')
  const [feedbackFocusId, setFeedbackFocusId] = useState<string | null>(null)
  const [workspaces, setWorkspaces] = useState<Workspace[]>([])
  const [showWorkspaceMenu, setShowWorkspaceMenu] = useState(false)
  const [workspaceStatus, setWorkspaceStatus] = useState<'loading' | 'ready' | 'empty' | 'error'>('loading')
  const [workspaceError, setWorkspaceError] = useState('')
  const [workspaceRetry, setWorkspaceRetry] = useState(0)
  const [accountError, setAccountError] = useState('')
  const [user, setUser] = useState<{ id: string; email: string; name: string; role?: UserRole; status?: string; feedback_limit?: number; copilot_feedback_limit?: number } | null>(null)
  const [overview, setOverview] = useState<Record<string, unknown> | null>(null)
  const [overviewError, setOverviewError] = useState('')
  const [overviewRefreshing, setOverviewRefreshing] = useState(false)
  const [showNotifications, setShowNotifications] = useState(false)
  const [notifications, setNotifications] = useState<AppNotification[]>([])
  const notificationsRef = useRef<HTMLDivElement>(null)
  const [profileMenu, setProfileMenu] = useState<'sidebar' | 'top' | null>(null)
  const [showSearch, setShowSearch] = useState(false)
  const [importVersion, setImportVersion] = useState(0)
  const [lastImport, setLastImport] = useState<{ fileName: string; accepted: number; importedAt: string } | null>(null)
  const [workspaceAgentRefreshBusy, setWorkspaceAgentRefreshBusy] = useState(false)
  const [workspaceAgentRefreshError, setWorkspaceAgentRefreshError] = useState('')
  const [workspaceAgentRefreshAccepted, setWorkspaceAgentRefreshAccepted] = useState(0)
  const [roadmapOutcome, setRoadmapOutcome] = useState<{ workspaceId: string; count: number | null; error: string }>({ workspaceId: '', count: null, error: '' })
  const [roadmapOutcomeRetry, setRoadmapOutcomeRetry] = useState(0)

  useEffect(() => {
    document.documentElement.dataset.theme = darkMode ? 'dark' : 'light'
    localStorage.setItem('nexora_theme', darkMode ? 'dark' : 'light')
  }, [darkMode])

  useEffect(() => {
    document.documentElement.lang = locale
    document.documentElement.dir = locale === 'ur' || locale === 'sd' || locale === 'ks' ? 'rtl' : 'ltr'
    localStorage.setItem('nexora_locale', locale)
  }, [locale])

  useEffect(() => {
    const handleUnauthorized = () => {
      setAuthenticated(false)
      setUser(null)
      setWorkspaceId('')
      setWorkspaces([])
      setOverview(null)
      setShowImport(false)
      setShowNotifications(false)
      setNotifications([])
      setWorkspaceStatus('loading')
    }
    window.addEventListener('nexora:unauthorized', handleUnauthorized)
    return () => window.removeEventListener('nexora:unauthorized', handleUnauthorized)
  }, [])

  useEffect(() => {
    if (!authenticated) return
    const handleApiError = (event: Event) => {
      const notice = (event as CustomEvent<ApiFailureNotice>).detail
      if (!notice || typeof notice.message !== 'string') return
      const notification: AppNotification = {
        ...notice,
        id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
        read: false,
      }
      setNotifications(current => {
        const latest = current[0]
        if (latest?.message === notification.message
          && latest.path === notification.path
          && Date.now() - Date.parse(latest.occurredAt) < 5000) return current
        return [notification, ...current].slice(0, 20)
      })
    }
    window.addEventListener('nexora:api-error', handleApiError)
    return () => window.removeEventListener('nexora:api-error', handleApiError)
  }, [authenticated])

  useEffect(() => {
    if (!showNotifications) return
    const closeOnOutsideClick = (event: PointerEvent) => {
      if (!notificationsRef.current?.contains(event.target as Node)) setShowNotifications(false)
    }
    window.addEventListener('pointerdown', closeOnOutsideClick)
    return () => window.removeEventListener('pointerdown', closeOnOutsideClick)
  }, [showNotifications])

  useEffect(() => {
    if (authenticated && window.location.pathname.toLowerCase().startsWith('/login')) {
      window.history.replaceState(null, '', '/')
    }
  }, [authenticated])

  useEffect(() => {
    const closeTransientUi = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setShowNotifications(false)
        setProfileMenu(null)
        setShowSearch(false)
        setShowWorkspaceMenu(false)
        setMobileNav(false)
        setShowImport(false)
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setShowSearch(true)
      }
    }
    window.addEventListener('keydown', closeTransientUi)
    return () => window.removeEventListener('keydown', closeTransientUi)
  }, [])

  const navigate = (nextPage: PageKey) => {
    if (nextPage === 'Admin' && user?.role !== 'admin') return
    if (nextPage === 'Product Manager' && user?.role !== 'analyst' && user?.role !== 'admin') return
    setPage(nextPage)
    setMobileNav(false)
    setShowWorkspaceMenu(false)
    setShowNotifications(false)
    setProfileMenu(null)
    setShowSearch(false)
  }
  const openEvidence = (feedbackId: string) => {
    setFeedbackFocusId(feedbackId)
    navigate('Feedback')
  }

  const switchWorkspace = (nextWorkspace: Workspace) => {
    if (nextWorkspace.id !== workspaceId) {
      setOverview(null)
      setWorkspaceId(nextWorkspace.id)
      localStorage.setItem('nexora_workspace_id', nextWorkspace.id)
    }
    setShowWorkspaceMenu(false)
  }

  const logout = () => {
    api.logout()
    localStorage.removeItem('nexora_workspace_id')
    setAuthenticated(false)
    setShowNotifications(false)
    setNotifications([])
    setUser(null)
    setWorkspaceId('')
    setWorkspaces([])
    setShowWorkspaceMenu(false)
    setOverview(null)
    setProfileMenu(null)
    setWorkspaceStatus('loading')
  }

  const refreshWorkspace = useCallback(async (showBusy = true) => {
    if (!workspaceId) return null
    if (showBusy) setOverviewRefreshing(true)
    try {
      const nextOverview = await api.overview(workspaceId)
      if (localStorage.getItem('nexora_workspace_id') === workspaceId) {
        setOverview(nextOverview)
        setOverviewError('')
        setImportVersion(version => version + 1)
      }
      return nextOverview
    } catch (error) {
      setOverviewError(error instanceof Error ? error.message : 'Unable to analyze workspace feedback.')
      return null
    } finally {
      if (showBusy) setOverviewRefreshing(false)
    }
  }, [workspaceId])

  const refreshWorkspaceAgentsAfterImport = useCallback(async (accepted: number) => {
    if (!workspaceId || accepted < 1) return
    setWorkspaceAgentRefreshBusy(true)
    setWorkspaceAgentRefreshError('')
    try {
      const currentOverview = await refreshWorkspace(false)
      if (!currentOverview) throw new Error('Sentiment analysis could not be refreshed, so workspace agents were not run.')
      let completed = false
      let streamError = ''
      await api.streamWorkspaceAgents(workspaceId, {
        trigger_question: `Feedback import batch with ${accepted} new records`,
        use_llm: true,
        response_language: locale,
      }, (event, data) => {
        if (event === 'completed') completed = true
        else if (event === 'error' && data && typeof data === 'object') {
          const eventData = data as Record<string, unknown>
          streamError = typeof eventData.detail === 'string' ? eventData.detail : 'Workspace agent analysis failed.'
        }
      })
      if (streamError) throw new Error(streamError)
      if (!completed) throw new Error('The workspace agent service closed without a completed response.')
      const updatedOverview = await refreshWorkspace(false)
      if (!updatedOverview) throw new Error('Workspace agents completed, but sentiment stats could not be reloaded.')
      window.dispatchEvent(new CustomEvent('nexora:workspace-agent-runs-updated', { detail: { workspaceId } }))
    } catch (error) {
      setWorkspaceAgentRefreshError(error instanceof Error ? error.message : 'Unable to refresh workspace agents after import.')
    } finally {
      setWorkspaceAgentRefreshBusy(false)
    }
  }, [locale, refreshWorkspace, workspaceId])

  const handleFeedbackImported = (fileName: string, result: { accepted: number; rejected: number; duplicates: number }) => {
    setLastImport({ fileName, accepted: result.accepted, importedAt: new Date().toLocaleString() })
    setWorkspaceAgentRefreshAccepted(result.accepted)
    setWorkspaceAgentRefreshError('')
    if (result.accepted > 0) void refreshWorkspaceAgentsAfterImport(result.accepted)
    else void refreshWorkspace(false)
  }

  useEffect(() => {
    if (!authenticated) return
    let active = true

    api.listWorkspaces().then(workspaces => {
      if (!active) return
      const savedId = localStorage.getItem('nexora_workspace_id')
      const selected = workspaces.find(workspace => workspace.id === savedId) ?? workspaces[0]
      if (!selected) {
        setOverview(null)
        setWorkspaceId('')
        setWorkspaces([])
        localStorage.removeItem('nexora_workspace_id')
        setWorkspaceStatus('empty')
      } else {
        setWorkspaces(workspaces)
        if (selected.id !== savedId) setOverview(null)
        setWorkspaceId(selected.id)
        localStorage.setItem('nexora_workspace_id', selected.id)
        setWorkspaceStatus('ready')
      }
    }).catch(error => {
      if (!active) return
      if (error instanceof RequestError && error.status === 401) {
        localStorage.removeItem('nexora_access_token')
        localStorage.removeItem('nexora_workspace_id')
        setAuthenticated(false)
        setUser(null)
        setWorkspaceId('')
        setWorkspaces([])
        setOverview(null)
        return
      }
      setWorkspaceStatus('error')
      setWorkspaceError(error instanceof Error ? error.message : 'Unable to load your workspaces.')
    })
    api.me().then(profile => {
      if (!active) return
      setUser(profile)
      setAccountError('')
      if (profile.role === 'admin') setPage('Admin')
      else if (profile.role === 'analyst') setPage('Product Manager')
    }).catch(error => {
      if (!active) return
      if (error instanceof RequestError && error.status === 401) {
        localStorage.removeItem('nexora_access_token')
        localStorage.removeItem('nexora_workspace_id')
        setAuthenticated(false)
        setUser(null)
        setWorkspaceId('')
        setWorkspaces([])
        setOverview(null)
        return
      }
      setAccountError(error instanceof Error ? error.message : 'Unable to load your account details.')
    })

    return () => { active = false }
  }, [authenticated, workspaceRetry])

  useEffect(() => {
    if (!authenticated || !workspaceId || workspaceStatus !== 'ready') return
    const initialRefresh = window.setTimeout(() => void refreshWorkspace(false), 0)
    return () => window.clearTimeout(initialRefresh)
  }, [authenticated, workspaceId, workspaceStatus, refreshWorkspace])

  useEffect(() => {
    if (!authenticated || !workspaceId) return
    if (page !== 'Overview') return
    let active = true
    api.workspaceArtifacts(workspaceId, 'roadmap-plan').then(artifacts => {
      if (!active) return
      const items = artifacts.flatMap(artifact =>
        Array.isArray(artifact.content.items) ? artifact.content.items : [],
      ).filter(isObject)
      setRoadmapOutcome({
        workspaceId,
        count: items.filter(item =>
          item.status === 'done' && (item.outcome_status ?? 'not_measured') === 'not_measured',
        ).length,
        error: '',
      })
    }).catch(error => {
      if (!active) return
      setRoadmapOutcome({
        workspaceId,
        count: null,
        error: error instanceof Error ? error.message : 'Unable to load roadmap outcome status.',
      })
    })
    return () => { active = false }
  }, [authenticated, workspaceId, page, roadmapOutcomeRetry])

  const activeWorkspace = workspaces.find(item => item.id === workspaceId)
  const currentRoadmapOutcome = roadmapOutcome.workspaceId === workspaceId ? roadmapOutcome : null
  const unreadNotifications = notifications.filter(item => !item.read).length
  const notificationButtonLabel = unreadNotifications
    ? `Open notifications, ${unreadNotifications} unread`
    : 'Open notifications'

  if (!authenticated) return <AuthScreen mode={authMode} onModeChange={setAuthMode} onAuthenticated={() => {
    window.history.replaceState(null, '', '/')
    setWorkspaceStatus('loading')
    setWorkspaceError('')
    setAccountError('')
    setAuthenticated(true)
  }} />
  if (workspaceStatus !== 'ready' && user?.role !== 'admin' && user?.role !== 'analyst') {
    return <WorkspaceGate
      status={workspaceStatus}
      error={workspaceError}
      onRetry={() => {
        setWorkspaceStatus('loading')
        setWorkspaceRetry(value => value + 1)
      }}
      onLogout={logout}
      onCreate={async (name, description) => {
        const workspace = await api.createWorkspace({ name, description })
        setOverview(null)
        setWorkspaceId(workspace.id)
        setWorkspaces(current => [...current, workspace])
        localStorage.setItem('nexora_workspace_id', workspace.id)
        setWorkspaceError('')
        setWorkspaceStatus('ready')
      }}
    />
  }

  return (
    <div className={`app ${collapsed ? 'sidebar-collapsed' : ''}`} data-role={user?.role ?? 'user'}>
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <aside className={`sidebar ${collapsed ? 'collapsed' : ''} ${mobileNav ? 'mobile-open' : ''}`}>
        <div className="sidebar-header"><button className="brand brand-button" onClick={() => navigate('Overview')} aria-label="Go to NEXORA home"><div className="brand-mark"><Sparkles size={18} /></div><span>NEXORA<span className="brand-muted"> Product Intelligence</span></span></button><button className="icon-btn sidebar-toggle" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}><Menu size={18} /></button></div>
        <div className="workspace-picker">
          <button className="workspace-switcher" aria-label="Change workspace" aria-expanded={showWorkspaceMenu} aria-controls="workspace-menu" onClick={() => setShowWorkspaceMenu(value => !value)}><div className="workspace-avatar">{(activeWorkspace?.name ?? user?.name ?? 'N').slice(0, 2).toUpperCase()}</div>{!collapsed && <><div className="workspace-name"><strong>{activeWorkspace?.name ?? (user?.name ? `${user.name}'s workspace` : 'Your workspace')}</strong><small>{workspaces.length} {workspaces.length === 1 ? 'workspace' : 'workspaces'}</small></div><ChevronDown size={16} /></>}</button>
          {showWorkspaceMenu && <div className="workspace-menu" id="workspace-menu" role="group" aria-label="Choose a workspace">{workspaces.map(workspace => <button key={workspace.id} className={workspace.id === workspaceId ? 'active' : ''} onClick={() => switchWorkspace(workspace)} aria-current={workspace.id === workspaceId ? 'true' : undefined}><span className="workspace-menu-avatar">{workspace.name.slice(0, 2).toUpperCase()}</span><span><strong>{workspace.name}</strong><small>{workspace.description || 'Product workspace'}</small></span>{workspace.id === workspaceId && <Check size={16} />}</button>)}</div>}
        </div>
        <nav id="main-navigation" aria-label="Main navigation">
          {navSections.map(section => {
            const visibleItems = section.items.filter(item =>
              (item.label !== 'Admin' || user?.role === 'admin')
              && (item.label !== 'Product Manager' || user?.role === 'analyst' || user?.role === 'admin'),
            )
            if (!visibleItems.length) return null
            return <div className="nav-section" key={section.label}>
              {!collapsed && <span className="sidebar-label">{translate(locale, section.label)}</span>}
              {visibleItems.map(({ label, icon: Icon }) => <button key={label} title={collapsed ? translate(locale, label) : undefined} className={`nav-item ${page === label ? 'active' : ''}`} onClick={() => navigate(label)} aria-current={page === label ? 'page' : undefined}><Icon size={19} /><span>{translate(locale, label)}</span>{label === 'AI Copilot' && !collapsed && <span className="new-dot">AI</span>}</button>)}
            </div>
          })}
        </nav>
        <div className="sidebar-bottom">
          <button className="import-sidebar" onClick={() => setShowImport(true)}><Upload size={18} />{!collapsed && translate(locale, 'Import feedback')}</button>
          <button className="profile" onClick={() => setProfileMenu(value => value === 'sidebar' ? null : 'sidebar')} aria-expanded={profileMenu === 'sidebar'}><div className="profile-avatar">{(user?.name || 'N').slice(0, 2).toUpperCase()}</div>{!collapsed && <div className="profile-copy"><strong>{user?.name || 'NEXORA user'}</strong><small>{user?.email || 'Product manager'}</small></div>}<MoreHorizontal size={17} /></button>
          {profileMenu === 'sidebar' && <div className="popover profile-menu"><button onClick={() => navigate('Settings')}><Settings size={15} />Settings</button><button onClick={logout}><ArrowLeft size={15} />Log out</button></div>}
        </div>
      </aside>
      {mobileNav && <button className="scrim" onClick={() => setMobileNav(false)} aria-label="Close navigation" />}
      <main className="main" id="main-content" tabIndex={-1}>
        <header className="topbar">
          <button className="icon-btn menu-btn" onClick={() => setMobileNav(value => !value)} aria-label={mobileNav ? 'Close navigation' : 'Open navigation'} aria-expanded={mobileNav} aria-controls="main-navigation"><Menu size={21} /></button>
          <div className="breadcrumbs"><span>{activeWorkspace?.name ?? (user?.name ? `${user.name}'s workspace` : 'Your workspace')}</span><ChevronRight size={14} /><strong>{translate(locale, page)}</strong></div>
          <div className="top-actions">
            <button className="icon-btn theme-toggle" type="button" onClick={() => setDarkMode(value => !value)} aria-label={darkMode ? 'Switch to light mode' : 'Switch to dark mode'} title={darkMode ? 'Switch to light mode' : 'Switch to dark mode'}>{darkMode ? <Sun size={18} /> : <Moon size={18} />}</button>
            <label className="locale-picker">
              <Languages size={16} aria-hidden="true" />
              <span className="sr-only">{translate(locale, 'Language')}</span>
              <select aria-label={translate(locale, 'Language')} value={locale} onChange={event => {
                if (isLocale(event.target.value)) setLocale(event.target.value)
              }}>
                {supportedLocales.map(item => <option value={item.code} key={item.code}>{item.name}</option>)}
              </select>
            </label>
            <button className="search-trigger" onClick={() => setShowSearch(true)} aria-label={`${translate(locale, 'Search NEXORA')} (Ctrl or Command + K)`}><Search size={17} /><span>{translate(locale, 'Search NEXORA')}</span><kbd>Ctrl K / ⌘ K</kbd></button>
            <button className="icon-btn" aria-label="Help" onClick={() => navigate('Settings')}><CircleHelp size={19} /></button>
            <div className="notification-anchor" ref={notificationsRef}>
              <button
                className="icon-btn notification"
                onClick={() => {
                  const opening = !showNotifications
                  setShowNotifications(opening)
                  if (opening) {
                    setNotifications(current => current.map(item => ({ ...item, read: true })))
                    setProfileMenu(null)
                  }
                }}
                aria-expanded={showNotifications}
                aria-controls="notification-menu"
                aria-label={notificationButtonLabel}
              >
                <Bell size={19} />
                {unreadNotifications > 0 && <span className="notification-badge" aria-hidden="true">{unreadNotifications > 9 ? '9+' : unreadNotifications}</span>}
              </button>
              {showNotifications && <section className="popover notification-menu" id="notification-menu" role="dialog" aria-label="Notifications">
                <div className="notification-menu-head">
                  <div><strong>Notifications</strong><small>{unreadNotifications ? `${unreadNotifications} unread` : 'You’re all caught up'}</small></div>
                  {notifications.length > 0 && <button className="notification-clear" type="button" onClick={() => setNotifications([])}>Clear all</button>}
                </div>
                {notifications.length > 0
                  ? <ul className="notification-list" aria-live="polite">
                    {notifications.map(item => <li className={`notification-item ${item.read ? 'read' : 'unread'}`} key={item.id}>
                      <span className={`notification-item-symbol ${item.kind}`} aria-hidden="true">{item.kind === 'analysis' ? 'AI' : '!'}</span>
                      <div className="notification-item-copy">
                        <strong>{item.kind === 'analysis' ? 'Analysis error' : item.kind === 'connection' ? 'Connection problem' : item.status && item.status >= 500 ? 'Server error' : 'Request failed'}</strong>
                        <p>{item.message}</p>
                        <small>{new Date(item.occurredAt).toLocaleString()}{item.status ? ` · HTTP ${item.status}` : ''}{item.path ? ` · ${item.path}` : ''}</small>
                      </div>
                    </li>)}
                  </ul>
                  : <p className="notification-empty">API and analysis errors will appear here as they happen.</p>}
              </section>}
            </div>
            <button className="top-avatar top-avatar-button" onClick={() => setProfileMenu(value => value === 'top' ? null : 'top')} aria-expanded={profileMenu === 'top'} aria-label="Open profile">{(user?.name || 'N').slice(0, 2).toUpperCase()}</button>
            {profileMenu === 'top' && <><button className="profile-scrim" onClick={() => setProfileMenu(null)} aria-label="Close profile menu" /><div className="popover top-profile-menu" role="dialog" aria-label="Profile menu"><div className="top-profile-head"><div><strong>{user?.name || 'NEXORA user'}</strong><small>{user?.email || 'Product manager'}</small></div><button className="icon-btn" onClick={() => setProfileMenu(null)} aria-label="Close profile menu"><X size={17} /></button></div><button onClick={() => navigate('Settings')}><Settings size={15} />Settings</button><button className="logout-action" onClick={logout}><ArrowLeft size={15} />Log out</button></div></>}
          </div>
        </header>
        <div className="content">{accountError && <p className="auth-error account-error" role="alert">{accountError}</p>}{workspaceError && (user?.role === 'admin' || user?.role === 'analyst') && <p className="auth-error account-error" role="alert">{workspaceError}</p>}{workspaceAgentRefreshError && <div className="workspace-agent-refresh-error" role="alert"><span>{workspaceAgentRefreshError}</span><button className="button secondary" onClick={() => void refreshWorkspaceAgentsAfterImport(workspaceAgentRefreshAccepted)}>Retry workspace update</button></div>}{page === 'Overview' ? <Overview user={user} data={overview} lastImport={lastImport} refreshing={overviewRefreshing} outcomeCount={currentRoadmapOutcome?.count ?? null} outcomeError={currentRoadmapOutcome?.error ?? ''} onRetryOutcomes={() => setRoadmapOutcomeRetry(value => value + 1)} onRefresh={() => void refreshWorkspace()} onImport={() => setShowImport(true)} onNavigate={navigate} /> : page === 'Admin' ? <AdminPage /> : page === 'Product Manager' ? <ProductManagerPage workspaceId={workspaceId} overview={overview} refreshing={overviewRefreshing} onRefresh={refreshWorkspace} onNavigate={navigate} /> : <PageView page={page} workspaceId={workspaceId} workspaceName={activeWorkspace?.name ?? 'Current workspace'} overview={overview} refreshToken={importVersion} feedbackFocusId={feedbackFocusId} locale={locale} onFeedbackFocusHandled={() => setFeedbackFocusId(null)} onOpenEvidence={openEvidence} onImport={() => setShowImport(true)} onNavigate={navigate} onWorkspaceUpdated={updated => setWorkspaces(current => current.map(item => item.id === updated.id ? updated : item))} onWorkspaceRefresh={() => refreshWorkspace(false)} />}</div>
      </main>
      {workspaceAgentRefreshBusy && <div className="copilot-analysis-toast" role="status" aria-live="polite"><span><RefreshCw size={17} className="refreshing" />Updating workspace sentiment and agents after feedback import…</span></div>}
      {showImport && <ImportModal workspaceId={workspaceId} onClose={() => setShowImport(false)} onImported={handleFeedbackImported} workspaceAnalysisBusy={workspaceAgentRefreshBusy} workspaceAnalysisError={workspaceAgentRefreshError} onRetryWorkspaceAnalysis={() => void refreshWorkspaceAgentsAfterImport(workspaceAgentRefreshAccepted)} />}
      {overviewError && <div className="auth-error" role="alert">{overviewError}</div>}
      {showSearch && <SearchOverlay role={user?.role} onClose={() => setShowSearch(false)} onNavigate={navigate} />}
    </div>
  )
}

function WorkspaceGate({ status, error, onRetry, onLogout, onCreate }: {
  status: 'loading' | 'empty' | 'error'
  error: string
  onRetry: () => void
  onLogout: () => void
  onCreate: (name: string, description: string) => Promise<void>
}) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [busy, setBusy] = useState(false)
  const [formError, setFormError] = useState('')

  const createWorkspace = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setFormError('')
    try {
      setBusy(true)
      await onCreate(name.trim(), description.trim())
    } catch (requestError) {
      setFormError(requestError instanceof Error ? requestError.message : 'Unable to create your workspace.')
    } finally {
      setBusy(false)
    }
  }

  return <main className="workspace-gate">
    <div className="gate-orb gate-orb-one" />
    <div className="gate-orb gate-orb-two" />
    <header className="gate-brand"><span className="brand-mark"><Sparkles size={18} /></span><strong>NEXORA</strong><span>Product Intelligence</span></header>
    <section className="gate-card" aria-labelledby="gate-title" aria-busy={status === 'loading'}>
      <div className="gate-icon">{status === 'loading' ? <RefreshCw size={22} /> : status === 'error' ? <LockKeyhole size={22} /> : <Building2 size={22} />}</div>
      <span className="eyebrow">{status === 'loading' ? 'Connecting securely' : status === 'error' ? 'Connection needed' : 'One last step'}</span>
      <h1 id="gate-title">{status === 'loading' ? 'Loading your workspace' : status === 'error' ? 'We could not reach your workspace' : 'Create your first workspace'}</h1>
      <p role={status === 'error' ? 'alert' : undefined}>{status === 'loading' ? 'Connecting your product signals and account details.' : status === 'error' ? error || 'Check the API connection, then try again.' : 'Bring customer feedback, product ideas, and decisions together in one shared space.'}</p>
      {status === 'loading' ? <div className="gate-loading" role="status"><span className="loading-dot" />Checking workspace access…</div> : null}
      {status === 'error' ? <div className="gate-actions"><button className="button primary" onClick={onRetry}><RefreshCw size={16} />Try again</button><button className="button secondary" onClick={onLogout}>Sign out</button></div> : null}
      {status === 'empty' ? <form className="gate-form" onSubmit={createWorkspace}>
        <label>Workspace name<input autoFocus required maxLength={80} value={name} onChange={event => setName(event.target.value)} placeholder="e.g. Acme Product Team" /></label>
        <label>Description <span className="optional-label">Optional</span><textarea rows={3} maxLength={240} value={description} onChange={event => setDescription(event.target.value)} placeholder="What is this workspace for?" /></label>
        {formError && <p className="auth-error" role="alert">{formError}</p>}
        <button className="button primary" type="submit" disabled={busy || !name.trim()}>{busy ? 'Creating workspace…' : 'Create workspace'}<ArrowUpRight size={16} /></button>
      </form> : null}
      {(status === 'loading' || status === 'empty') && <button className="gate-signout" onClick={onLogout}>Sign out</button>}
    </section>
    <p className="gate-footnote">Your workspace is private to your account and its authorized members.</p>
  </main>
}

type AuthMode = 'signin' | 'register' | 'verify' | 'forgot' | 'reset'

const oauthErrorMessages: Record<string, string> = {
  provider_not_configured: 'This sign-in provider is not configured yet. Contact your administrator.',
  provider_cancelled: 'Sign-in was cancelled. You can try again whenever you’re ready.',
  provider_auth_failed: 'The provider could not verify your account. Please try again.',
  oauth_state_invalid: 'This sign-in attempt expired or could not be verified. Please try again.',
  email_not_available: 'The provider did not share an email address. Allow email access and try again.',
  email_not_verified: 'Verify your Google email address before using it to create or access an account.',
  account_not_found: 'No account is linked to this provider yet. Choose Create an account to get started.',
  account_conflict: 'This email belongs to an existing account. Sign in using that account’s current method.',
  account_role_mismatch: 'This account has a different account type. Select its existing account type and try again.',
  admin_registration_disabled: 'Administrator accounts can only be created by an administrator.',
  account_awaiting_approval: 'Your Product Manager access request is awaiting administrator approval.',
  account_inactive: 'This account is currently inactive. Contact your administrator.',
}

function downloadCsv(filename: string, rows: Array<Array<string | number>>) {
  const escapeCell = (value: string | number) => {
    let text = String(value)
    if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`
    return `"${text.replace(/"/g, '""')}"`
  }
  const content = '\uFEFF' + rows.map(row => row.map(escapeCell).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function agentFindingLines(agent: MultiAgentAgent): string[] {
  const output = agent.output
  const lines = [agent.summary, ...agent.findings.map(finding => `${finding.title}: ${finding.detail}`)]
  if (agent.role === 'strategy') {
    lines.push(...agent.recommendations.map(item => `${item.category.replace(/_/g, ' ')}: ${item.title} — ${item.business_value}`))
  }
  if (agent.role === 'prioritization' && Array.isArray(output.opportunities)) {
    const opportunities = output.opportunities as MultiAgentResult['rice']
    lines.push(...opportunities.map(item => `${item.title}: ${item.score_status === 'calculated' && item.score !== null ? `RICE ${item.score.toFixed(2)}` : `insufficient data (${item.missing_information.join(', ')})`}`))
  }
  if (agent.role === 'delivery' && output.delivery_plan && typeof output.delivery_plan === 'object') {
    const plan = output.delivery_plan as Record<string, unknown>
    lines.push(`${String(plan.title ?? 'Delivery plan')}: ${String(plan.problem_statement ?? plan.proposed_solution ?? '')}`)
  } else if (agent.role === 'delivery' && typeof output.not_ready_reason === 'string') {
    lines.push(output.not_ready_reason)
  }
  return [...new Set(lines.map(line => line.trim()).filter(Boolean))]
}

function strategyReportCsvRows(
  report: Record<string, unknown>,
  formatDate: (value?: string | null) => string,
): Array<Array<string | number>> {
  const asRecord = (value: unknown): Record<string, unknown> =>
    value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}
  const asRecords = (value: unknown) => Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === 'object' && !Array.isArray(item))
    : []
  const asStrings = (value: unknown) => Array.isArray(value)
    ? value.filter((item): item is string => typeof item === 'string')
    : []
  const analytics = asRecord(report.analytics)
  const counts = asRecord(analytics.counts)
  const percentages = asRecord(analytics.percentages)
  const sentiments = [
    { name: 'Positive', count: Number(counts.positive ?? 0), percentage: Number(percentages.positive ?? 0) },
    { name: 'Neutral', count: Number(counts.neutral ?? 0), percentage: Number(percentages.neutral ?? 0) },
    { name: 'Negative', count: Number(counts.negative ?? 0), percentage: Number(percentages.negative ?? 0) },
  ]
  const reportingPeriod = asRecord(report.reporting_period)
  const agents = (Array.isArray(report.agent_findings) ? report.agent_findings : [])
    .map(streamAgent).filter((agent): agent is MultiAgentAgent => agent !== null)
  const citations = Array.isArray(report.citations) ? report.citations as MultiAgentResult['citations'] : []
  const trends = asRecord(analytics.trends)
  const rows: Array<Array<string | number>> = [
    ['Section', 'Metric', 'Value', 'Details'],
    ['Report', 'Title', String(report.title ?? 'Executive strategy report'), ''],
    ['Report', 'Generated', formatDate(typeof report.generated_at === 'string' ? report.generated_at : null), ''],
    ['Report', 'Analysis ID', String(report.analysis_id ?? ''), ''],
    ['Executive summary', 'Summary', String(report.executive_summary ?? ''), ''],
    ['Reporting period', 'Start', formatDate(typeof reportingPeriod.start === 'string' ? reportingPeriod.start : null), ''],
    ['Reporting period', 'End', formatDate(typeof reportingPeriod.end === 'string' ? reportingPeriod.end : null), ''],
    ['Sentiment', 'Total analyzed', Number(analytics.total ?? 0), ''],
  ]
  for (const section of ['customer_signal', 'strategic_priorities', 'recommended_next_steps', 'risks']) {
    for (const value of asStrings(report[section])) rows.push([section.replace(/_/g, ' '), section, value, ''])
  }
  for (const sentiment of sentiments) rows.push(['Sentiment', sentiment.name, sentiment.count, `${sentiment.percentage}%`])
  for (const agent of agents) {
    rows.push(['Agent', agent.role, agent.status, `${agent.processing_time_ms} ms`])
    for (const finding of agentFindingLines(agent)) rows.push(['Agent finding', agent.role, finding, ''])
  }
  for (const citation of citations) rows.push(['Supporting evidence', citation.id, citation.excerpt, citation.source])
  for (const item of asRecords(analytics.themes)) rows.push(['Theme', String(item.label ?? 'Theme'), Number(item.count ?? 0), ''])
  for (const item of asRecords(analytics.aspects)) rows.push(['Aspect', String(item.aspect ?? 'Aspect'), Number(item.mentions ?? 0), `${Math.round(Number(item.negative_share ?? 0) * 100)}% negative`])
  for (const item of asRecords(analytics.insights)) rows.push(['Analysis insight', String(item.title ?? 'Finding'), String(item.detail ?? ''), `${String(item.confidence ?? 'Unrated')} confidence`])
  for (const granularity of ['day', 'week', 'month']) {
    for (const item of asRecords(trends[granularity])) {
      rows.push([`${granularity} trend`, String(item.bucket ?? ''), Number(item.count ?? 0), `${item.positive_pct ?? 0}% positive; ${item.negative_pct ?? 0}% negative`])
    }
  }
  return rows
}

function SearchOverlay({ role, onClose, onNavigate }: { role?: UserRole; onClose: () => void; onNavigate: (page: PageKey) => void }) {
  const [query, setQuery] = useState('')
  const matches = navItems.filter(item => (item.label !== 'Admin' || role === 'admin')
    && (item.label !== 'Product Manager' || role === 'analyst' || role === 'admin')
    && item.label.toLowerCase().includes(query.toLowerCase()))
  return <div className="overlay-backdrop" onMouseDown={onClose}><div className="search-dialog" role="dialog" aria-modal="true" aria-label="Search NEXORA" onMouseDown={event => event.stopPropagation()}><div className="input-wrap"><Search size={17} /><input autoFocus value={query} onChange={event => setQuery(event.target.value)} placeholder="Search pages and workspace actions" /><kbd>ESC</kbd></div><div className="search-results">{matches.map(item => { const Icon = item.icon; return <button key={item.label} onClick={() => onNavigate(item.label)}><Icon size={17} />{item.label}<ChevronRight size={15} /></button> })}{!matches.length && <p>No matching pages.</p>}</div></div></div>
}

function AuthTextField({ id, label, icon, error, children }: { id: string; label: string; icon: ReactNode; error?: string; children: ReactNode }) {
  return <div className="auth-field"><label htmlFor={id}>{label}</label><div className="auth-input-shell">{children}<span className="auth-field-icon" aria-hidden="true">{icon}</span></div>{error && <p className="auth-input-error" id={`${id}-error`} role="alert">{error}</p>}</div>
}

function AuthRoleCards({ role, onChange, mode }: { role: UserRole; onChange: (role: 'user' | 'analyst') => void; mode: 'signin' | 'register' }) {
  return <fieldset className="auth-role-fieldset">
    <legend>{mode === 'register' ? 'Choose your account type' : 'Sign in as'}</legend>
    <div className="auth-role-cards">
      <label className={`auth-role-card ${role === 'user' ? 'selected' : ''}`}>
        <input type="radio" name="account-role" value="user" checked={role === 'user'} onChange={() => onChange('user')} />
        <span className="auth-role-icon"><Users size={18} /></span>
        <span className="auth-role-copy"><strong>Standard User</strong><small>Personal workspace · immediate access</small></span>
        <Check className="auth-role-check" size={17} aria-hidden="true" />
      </label>
      <label className={`auth-role-card ${role === 'analyst' ? 'selected' : ''}`}>
        <input type="radio" name="account-role" value="analyst" checked={role === 'analyst'} onChange={() => onChange('analyst')} />
        <span className="auth-role-icon"><Building2 size={18} /></span>
        <span className="auth-role-copy"><strong>Product Manager / Analyst</strong><small>Email verification and admin approval</small></span>
        <Check className="auth-role-check" size={17} aria-hidden="true" />
      </label>
    </div>
    <p className="auth-role-note" aria-live="polite">{role === 'analyst' ? 'Product Manager dashboards unlock after your email is verified and an administrator approves your request.' : 'Create a private workspace and start using NEXORA right away.'}</p>
  </fieldset>
}

function AuthWorkflowPreview() {
  return <figure className="auth-workflow">
    <figcaption><span className="auth-workflow-eyebrow">A connected product workflow</span><strong>From customer signal to delivery</strong></figcaption>
    <div className="auth-workflow-steps">
      <div className="auth-workflow-step"><span className="auth-workflow-icon signal"><MessageSquare size={18} /></span><span><strong>Customer feedback</strong><small>Listen to customer needs</small></span></div>
      <ArrowRight className="auth-workflow-arrow" size={17} aria-hidden="true" />
      <div className="auth-workflow-step"><span className="auth-workflow-icon insight"><Lightbulb size={18} /></span><span><strong>Product insight</strong><small>Find evidence-backed themes</small></span></div>
      <ArrowRight className="auth-workflow-arrow" size={17} aria-hidden="true" />
      <div className="auth-workflow-step"><span className="auth-workflow-icon delivery"><Flag size={18} /></span><span><strong>Roadmap delivery</strong><small>Turn priorities into action</small></span></div>
    </div>
  </figure>
}

function passwordStrength(password: string) {
  const checks = [
    password.length >= 8,
    password.length >= 12,
    /[a-z]/.test(password) && /[A-Z]/.test(password),
    /\d/.test(password),
    /[^A-Za-z0-9]/.test(password),
  ]
  const score = checks.filter(Boolean).length
  const label = !password ? 'Use at least 8 characters' : password.length < 8 ? 'Too short' : score < 3 ? 'Weak' : score < 5 ? 'Good' : 'Strong'
  return { score, label, strength: password.length < 8 ? 'weak' : score < 3 ? 'weak' : score < 5 ? 'good' : 'strong' }
}

function AuthScreen({ mode, onModeChange, onAuthenticated }: { mode: AuthMode; onModeChange: (mode: AuthMode) => void; onAuthenticated: () => void }) {
  const [showPassword, setShowPassword] = useState(false)
  const [loginRole, setLoginRole] = useState<UserRole>(() => loginRoleFromPath(window.location.pathname))
  const [remember, setRemember] = useState(true)
  const [code, setCode] = useState(['', '', '', '', '', ''])
  const [emailValue, setEmailValue] = useState('')
  const [emailTouched, setEmailTouched] = useState(false)
  const [passwordValue, setPasswordValue] = useState('')
  const [authError, setAuthError] = useState(() => {
    const error = new URLSearchParams(window.location.hash.slice(1)).get('oauth_error')
    return error ? oauthErrorMessages[error] ?? 'Unable to sign in with that provider. Please try again.' : ''
  })
  const [busy, setBusy] = useState(() => new URLSearchParams(window.location.hash.slice(1)).has('oauth_code'))
  const [challengeId, setChallengeId] = useState('')
  const [verificationEmail, setVerificationEmail] = useState('')
  const [authSuccess, setAuthSuccess] = useState('')
  const [registration, setRegistration] = useState<{ name: string; email: string; role: 'user' | 'analyst'; notificationSent?: boolean | null; notificationDetail?: string | null } | null>(null)
  const [oauthProviders, setOauthProviders] = useState<{ google: boolean; microsoft: boolean } | null>(null)
  const [oauthAvailabilityError, setOauthAvailabilityError] = useState(false)
  const oauthResultHandled = useRef(false)
  const otpInputs = useRef<Array<HTMLInputElement | null>>([])
  const approvalDialog = useRef<HTMLElement | null>(null)
  const approvalContinue = useRef<HTMLButtonElement | null>(null)
  const isVerify = mode === 'verify'
  const emailError = emailTouched && emailValue.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailValue.trim())
    ? 'Enter a valid email address.'
    : ''
  const strength = passwordStrength(passwordValue)
  const selectLoginRole = (role: UserRole) => {
    setLoginRole(role)
    window.history.replaceState(null, '', loginPathForRole(role))
  }
  const changeMode = (nextMode: AuthMode) => {
    setAuthError('')
    setAuthSuccess('')
    setPasswordValue('')
    if (mode === 'reset' && nextMode !== 'reset') clearPasswordResetTokenFromUrl()
    onModeChange(nextMode)
  }

  useEffect(() => {
    if (oauthResultHandled.current) return
    const fragment = new URLSearchParams(window.location.hash.slice(1))
    const oauthCode = fragment.get('oauth_code')
    const oauthError = fragment.get('oauth_error')
    if (!oauthCode && !oauthError) return
    oauthResultHandled.current = true
    window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
    if (oauthError || !oauthCode) return
    api.exchangeOAuthCode(oauthCode).then(result => {
      localStorage.setItem('nexora_access_token', result.access_token)
      onAuthenticated()
    }).catch(error => {
      setAuthError(error instanceof Error ? error.message : 'Unable to complete provider sign-in.')
    }).finally(() => setBusy(false))
  }, [onAuthenticated])

  useEffect(() => {
    let active = true
    api.authProviders().then(providers => {
      if (active) setOauthProviders(providers)
    }).catch(() => {
      if (active) setOauthAvailabilityError(true)
    })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (registration) approvalContinue.current?.focus()
  }, [registration])

  const title = mode === 'register'
    ? loginRole === 'analyst' ? 'Request Product Manager access' : 'Create your workspace'
    : mode === 'forgot' ? 'Reset your password'
      : mode === 'reset' ? 'Choose a new password'
        : isVerify ? 'Verify your identity'
          : loginRole === 'admin' ? 'Administrator sign in' : 'Welcome back'
  const subtitle = mode === 'register'
    ? loginRole === 'analyst' ? 'Submit your request for a product workspace. Email verification and administrator approval are required before access.' : 'Create a private workspace and start turning customer feedback into product decisions.'
    : mode === 'forgot' ? 'Enter your email and we’ll send a secure password reset link.'
      : mode === 'reset' ? 'Choose a strong password to protect your workspace.'
        : isVerify ? `Enter the 6-digit code sent to ${verificationEmail || 'your email address'}.`
          : 'Sign in to your product intelligence workspace.'

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setAuthError('')
    setAuthSuccess('')
    const form = new FormData(event.currentTarget)
    const email = String(form.get('email') ?? '').trim()
    const password = String(form.get('password') ?? '')
    try {
      setBusy(true)
      if (mode === 'signin') {
        const result = await api.login({ email, password, role: loginRole })
        setChallengeId(result.challenge_id)
        setVerificationEmail(result.email)
        changeMode('verify')
      } else if (mode === 'register') {
        const name = String(form.get('name') ?? '').trim()
        const role = loginRole === 'analyst' ? 'analyst' : 'user'
        const result = await api.register({ name, email, password, role })
        setRegistration({ name, email, role, notificationSent: result.notification_sent, notificationDetail: result.notification_detail })
      } else if (mode === 'verify') {
        if (code.join('').length !== 6) throw new Error('Enter the 6-digit code from your email to continue.')
        const result = await api.verifyLogin({ challenge_id: challengeId, code: code.join('') })
        localStorage.setItem('nexora_access_token', result.access_token)
        onAuthenticated()
      } else if (mode === 'forgot') {
        await api.forgotPassword(email)
        setAuthSuccess('If an account exists, a password reset email has been sent.')
      } else {
        const token = new URLSearchParams(window.location.search).get('reset_token') ?? String(form.get('token') ?? '')
        await api.resetPassword(token, password)
        changeMode('signin')
        setAuthSuccess('Your password has been updated. Sign in with your new password.')
      }
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : 'Unable to complete that request.')
    } finally {
      setBusy(false)
    }
  }

  const handleCodeChange = (index: number, value: string) => {
    const digit = value.replace(/\D/g, '').slice(-1)
    const next = [...code]
    next[index] = digit
    setCode(next)
    if (digit && index < next.length - 1) otpInputs.current[index + 1]?.focus()
  }
  const handleCodePaste = (event: React.ClipboardEvent<HTMLInputElement>) => {
    const digits = event.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6)
    if (!digits) return
    event.preventDefault()
    setCode([...digits, ...Array(6 - digits.length).fill('')])
    otpInputs.current[Math.min(digits.length, 5)]?.focus()
  }
  const handleApprovalKeyDown = (event: React.KeyboardEvent<HTMLElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault()
      setRegistration(null)
      return
    }
    if (event.key !== 'Tab') return
    const focusable = approvalDialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input:not(:disabled)')
    if (!focusable?.length) return
    const first = focusable[0]
    const last = focusable[focusable.length - 1]
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault()
      first.focus()
    }
  }

  const registrationRole = loginRole === 'analyst' ? 'analyst' : 'user'
  const enabledOAuthProviders = oauthProviders && Object.entries(oauthProviders).filter(([, enabled]) => enabled).map(([provider]) => provider)
  const startOAuth = (provider: 'google' | 'microsoft') => {
    setAuthError('')
    window.location.assign(api.oauthStartUrl(provider, mode === 'register' ? 'register' : 'signin', loginRole))
  }

  return <div className="auth-page">
    <div className="auth-background-glow auth-background-glow-one" aria-hidden="true" />
    <div className="auth-background-glow auth-background-glow-two" aria-hidden="true" />
    <header className="auth-brand">
      <div className="auth-brand-mark"><Sparkles size={18} aria-hidden="true" /></div>
      <strong>NEXORA</strong><span>Product Intelligence</span>
    </header>
    <main className="auth-layout">
      <section className="auth-story" aria-labelledby="auth-story-title">
        <div className="auth-kicker"><span className="auth-live-dot" />THE SIGNAL LAYER FOR PRODUCT TEAMS</div>
        <h1 id="auth-story-title">Turn customer voice<br /><em>into momentum.</em></h1>
        <p className="auth-story-copy">A calm, evidence-led workspace to understand what customers need, prioritize what matters, and move your product forward with confidence.</p>
        <ul className="auth-benefits">
          <li><Check size={16} aria-hidden="true" /><span>Find patterns across customer feedback</span></li>
          <li><Check size={16} aria-hidden="true" /><span>Prioritize opportunities with evidence</span></li>
          <li><Check size={16} aria-hidden="true" /><span>Connect product decisions to delivery</span></li>
        </ul>
        <AuthWorkflowPreview />
      </section>
      <section className="auth-card" aria-labelledby="auth-title">
        <div className="auth-card-head">
          <div className="auth-card-icon">{isVerify ? <ShieldCheck size={22} /> : mode === 'forgot' || mode === 'reset' ? <KeyRound size={22} /> : <Sparkles size={22} />}</div>
          <div className="auth-eyebrow">{isVerify ? 'EMAIL VERIFICATION' : loginRole === 'admin' ? 'RESTRICTED ADMIN ACCESS' : 'NEXORA SECURE ACCESS'}</div>
          <h2 id="auth-title">{title}</h2>
          <p>{subtitle}</p>
        </div>
        <form className="auth-form" onSubmit={submit}>
          {mode === 'register' && <AuthTextField id="register-name" label="Full name" icon={<Users size={17} />}>
            <input id="register-name" name="name" className="auth-input" required maxLength={120} autoComplete="name" placeholder="Jordan Davis" />
          </AuthTextField>}
          {mode !== 'verify' && mode !== 'reset' && <AuthTextField id="auth-email" label="Email address" icon={<Mail size={17} />} error={emailError}>
            <input id="auth-email" name="email" className="auth-input" required type="email" autoComplete="email" value={emailValue} onChange={event => { setEmailValue(event.target.value); setEmailTouched(true) }} onBlur={() => setEmailTouched(true)} aria-invalid={Boolean(emailError)} aria-describedby={emailError ? 'auth-email-error' : undefined} placeholder="you@company.com" />
          </AuthTextField>}
          {(mode === 'signin' || mode === 'register') && (loginRole === 'admin' ? <p className="auth-admin-note"><ShieldCheck size={16} />Administrator access is limited to provisioned accounts.</p> : <AuthRoleCards role={registrationRole} onChange={selectLoginRole} mode={mode} />)}
          {(mode === 'signin' || mode === 'register' || mode === 'reset') && <div className="auth-field">
            <label htmlFor="auth-password">{mode === 'reset' ? 'New password' : 'Password'}</label>
            <div className="auth-input-shell auth-password-shell">
              <LockKeyhole size={17} className="auth-field-icon auth-password-icon" aria-hidden="true" />
              <input id="auth-password" name="password" className="auth-input" required minLength={mode === 'register' || mode === 'reset' ? 8 : 1} maxLength={128} type={showPassword ? 'text' : 'password'} autoComplete={mode === 'reset' || mode === 'register' ? 'new-password' : 'current-password'} value={passwordValue} onChange={event => setPasswordValue(event.target.value)} aria-describedby={mode === 'register' ? 'password-strength' : undefined} placeholder={mode === 'register' || mode === 'reset' ? 'At least 8 characters' : 'Enter your password'} />
              <button type="button" className="auth-password-toggle" aria-label={showPassword ? 'Hide password' : 'Show password'} aria-pressed={showPassword} onClick={() => setShowPassword(value => !value)}>{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button>
            </div>
            {mode === 'register' && <div className={`password-strength ${strength.strength}`} id="password-strength" aria-live="polite">
              <div className="password-strength-bars" aria-hidden="true">{Array.from({ length: 5 }, (_, index) => <span key={index} className={index < strength.score ? 'filled' : ''} />)}</div>
              <span>{strength.label}</span>
            </div>}
          </div>}
          {isVerify && <div className="auth-otp" aria-label="Email verification code">
            {code.map((value, index) => <input key={index} ref={element => { otpInputs.current[index] = element }} aria-label={`Verification digit ${index + 1} of 6`} inputMode="numeric" autoComplete={index === 0 ? 'one-time-code' : 'off'} maxLength={1} value={value} onChange={event => handleCodeChange(index, event.target.value)} onPaste={handleCodePaste} onKeyDown={event => { if (event.key === 'Backspace' && !value && index > 0) otpInputs.current[index - 1]?.focus(); if (event.key === 'ArrowLeft' && index > 0) otpInputs.current[index - 1]?.focus(); if (event.key === 'ArrowRight' && index < 5) otpInputs.current[index + 1]?.focus() }} />)}
          </div>}
          {authSuccess && <p className="auth-success" role="status">{authSuccess}</p>}
          {authError && <p className="auth-error" role="alert">{authError}</p>}
          {mode === 'signin' && <div className="auth-options">
            <label className="auth-remember"><input type="checkbox" checked={remember} onChange={event => setRemember(event.target.checked)} /><span>Keep me signed in</span></label>
            <button type="button" className="auth-link" onClick={() => changeMode('forgot')}>Forgot password?</button>
          </div>}
          <button className="auth-submit" type="submit" disabled={busy}>
            {busy ? <><span className="auth-spinner" aria-hidden="true" />Please wait…</> : mode === 'register' ? registrationRole === 'analyst' ? 'Submit for approval' : 'Create my workspace' : isVerify ? 'Verify and continue' : mode === 'forgot' ? 'Send reset link' : mode === 'reset' ? 'Update password' : 'Sign in'}
            {!busy && <ArrowUpRight size={17} aria-hidden="true" />}
          </button>
        </form>
        {isVerify && <button className="auth-resend" type="button" disabled={busy} onClick={async () => { try { setBusy(true); setAuthError(''); const result = await api.resendLogin(challengeId); setAuthSuccess(result.message); setCode(['', '', '', '', '', '']); otpInputs.current[0]?.focus() } catch (error) { setAuthError(error instanceof Error ? error.message : 'Unable to resend the code.') } finally { setBusy(false) } }}>Didn’t receive a code? <strong>Resend</strong></button>}
        {(mode === 'signin' || mode === 'register') && enabledOAuthProviders && enabledOAuthProviders.length > 0 && <>
          <div className="auth-divider"><span>or continue with</span></div>
          <div className="auth-providers">
            {oauthProviders?.google && <button type="button" onClick={() => startOAuth('google')} aria-label={mode === 'register' ? 'Create account with Google' : 'Sign in with Google'}><span className="google-provider-mark" aria-hidden="true">G</span>Google</button>}
            {oauthProviders?.microsoft && <button type="button" onClick={() => startOAuth('microsoft')} aria-label={mode === 'register' ? 'Create account with Microsoft' : 'Sign in with Microsoft'}><span className="microsoft-provider-mark" aria-hidden="true"><i /><i /><i /><i /></span>Microsoft</button>}
          </div>
        </>}
        {(mode === 'signin' || mode === 'register') && oauthAvailabilityError && <p className="auth-provider-note" role="status">Social sign-in is unavailable right now. You can continue with email.</p>}
        {(mode === 'signin' || mode === 'register') && <div className="auth-switch">
          <span>{mode === 'signin' ? 'New to NEXORA?' : 'Already have a workspace?'}</span>
          <button type="button" onClick={() => { selectLoginRole('user'); changeMode(mode === 'signin' ? 'register' : 'signin') }}>{mode === 'signin' ? 'Create an account' : 'Sign in'}</button>
        </div>}
        {mode === 'signin' && loginRole !== 'admin' && <button type="button" className="auth-admin-link" onClick={() => selectLoginRole('admin')}>Administrator sign in</button>}
        {mode === 'signin' && loginRole === 'admin' && <button type="button" className="auth-admin-link" onClick={() => selectLoginRole('user')}>Use a standard account</button>}
        {(mode === 'forgot' || mode === 'reset') && <button type="button" className="auth-back-link" onClick={() => changeMode('signin')}><ArrowLeft size={15} />Back to sign in</button>}
      </section>
    </main>
    <footer className="auth-footer"><span>© 2026 NEXORA Product Intelligence</span><span><a href="#privacy">Privacy</a><a href="#security">Security</a><a href="#help">Help center</a></span></footer>
    {registration && <div className="approval-backdrop">
      <section ref={approvalDialog} className="approval-dialog" role="dialog" aria-modal="true" aria-labelledby="registration-title" onKeyDown={handleApprovalKeyDown}>
        <div className={`approval-mark ${registration.role === 'analyst' ? 'pending' : 'ready'}`}>{registration.role === 'analyst' ? <ShieldCheck size={23} /> : <Check size={23} />}</div>
        <span className="approval-eyebrow">{registration.role === 'analyst' ? 'REQUEST SUBMITTED' : 'ACCOUNT CREATED'}</span>
        <h2 id="registration-title">{registration.role === 'analyst' ? 'Your request is with the admin team.' : 'Your workspace is ready.'}</h2>
        <p>{registration.role === 'analyst' ? `Thanks, ${registration.name}. An administrator must approve your Product Manager access. After approval, complete the email sign-in code to open restricted dashboards.` : `Thanks, ${registration.name}. Sign in to open your new NEXORA workspace and verify your email with the six-digit code.`}</p>
        <div className="approval-email"><Mail size={18} aria-hidden="true" /><span><strong>Account email</strong><small>{registration.email}</small></span></div>
        {registration.role === 'analyst' && <p className="approval-notice" role="status">{registration.notificationSent === true ? 'The administrator has also been notified by email.' : registration.notificationSent === false ? `The request is saved in the admin dashboard, but the notification email was not sent. ${registration.notificationDetail ?? ''}` : 'Your access request is waiting for administrator review.'}</p>}
        <button ref={approvalContinue} className="auth-submit approval-continue" type="button" onClick={() => { setRegistration(null); setAuthSuccess(''); changeMode('signin') }}>Return to sign in <ArrowUpRight size={17} aria-hidden="true" /></button>
      </section>
    </div>}
  </div>
}
function Overview({ user, data, lastImport, refreshing, outcomeCount, outcomeError, onRetryOutcomes, onRefresh, onImport, onNavigate }: {
  user: { name: string } | null
  data: Record<string, unknown> | null
  lastImport: { fileName: string; accepted: number; importedAt: string } | null
  refreshing: boolean
  outcomeCount: number | null
  outcomeError: string
  onRetryOutcomes: () => void
  onRefresh: () => void
  onImport: () => void
  onNavigate: (page: PageKey) => void
}) {
  const [noticeVisible, setNoticeVisible] = useState(true)
  const [showGuide, setShowGuide] = useState(false)
  const summary = data?.summary as { received?: number; analyzed?: number; percentages?: Record<string, number>; counts?: Record<string, number> } | undefined
  const total = summary?.received ?? 0
  const positive = summary?.percentages?.positive ?? 0
  const isEmpty = total === 0
  const trend = ((data?.trend as { buckets?: Array<{ bucket: string; count: number }> } | undefined)?.buckets ?? []).slice(-6)
  const volume = trend.map(item => ({ month: item.bucket, value: item.count }))
  const sentiment = [
    { name: 'Positive', value: summary?.percentages?.positive ?? 0, color: '#2d8a68' },
    { name: 'Neutral', value: summary?.percentages?.neutral ?? 0, color: '#9aa7b8' },
    { name: 'Negative', value: summary?.percentages?.negative ?? 0, color: '#d4665d' },
  ]
  const allThemes = (data?.themes as Array<{ label?: string; count?: number }> | undefined) ?? []
  const themes = allThemes.slice(0, 5)
  const analyzed = summary?.analyzed ?? 0
  const coverage = total ? Math.round((analyzed / total) * 100) : 0
  return <div className="page">
    <div className="page-header"><div><div className="eyebrow"><span className="live-dot" />NEXORA workspace overview</div><h1>Welcome, {user?.name || 'there'}</h1><p>{isEmpty ? 'Your workspace is ready. Import customer feedback to create your first insight.' : 'Understand customer needs and turn insights into better product decisions.'}</p></div><div className="header-actions"><button className="button secondary" onClick={() => void onRefresh()} disabled={refreshing}><RefreshCw size={16} className={refreshing ? 'refreshing' : ''} />{refreshing ? 'Analyzing…' : 'Refresh analysis'}</button><button className="button secondary" onClick={() => setShowGuide(true)}><BookOpen size={17} />Quick start</button><button className="button primary" onClick={onImport}><Upload size={17} />Import feedback</button></div></div>
    {noticeVisible && <div className="notice"><div className="notice-icon"><Sparkles size={17} /></div><div><strong>{isEmpty ? 'Start with your first customer signal.' : 'Your latest customer signal is ready.'}</strong><p>{isEmpty ? 'Upload a CSV or JSON file and NEXORA will analyze sentiment, themes, and pain points.' : `${total} feedback records analyzed. Review the latest opportunities when you have a moment.`}</p></div>{!isEmpty && <button className="text-button" onClick={() => onNavigate('Insights')}>Review insights <ArrowUpRight size={15} /></button>}<button className="notice-close" onClick={() => setNoticeVisible(false)} aria-label="Dismiss"><X size={16} /></button></div>}
    <section className="metric-grid">
      <MetricCard label="Total feedback" value={String(total)} detail={isEmpty ? 'Import feedback to begin' : 'Records received in this workspace'} icon={<MessageSquare size={18} />} tone="blue" title="Number of persisted feedback records received by the latest analysis." />
      <MetricCard label="Positive sentiment" value={`${positive}%`} detail={isEmpty ? 'Awaiting your first analysis' : `${summary?.counts?.positive ?? 0} classified records`} icon={<Smile size={18} />} tone="green" title="Share of analyzed feedback classified as positive by the configured sentiment engine." />
      <MetricCard label="Negative sentiment" value={`${summary?.percentages?.negative ?? 0}%`} detail={isEmpty ? 'Awaiting your first analysis' : `${summary?.counts?.negative ?? 0} classified records`} icon={<Frown size={18} />} tone="amber" title="Share of analyzed feedback classified as negative by the configured sentiment engine." action={() => onNavigate('Insights')} />
      <MetricCard label="Classified coverage" value={`${coverage}%`} detail={isEmpty ? 'No feedback analyzed yet' : `${analyzed} of ${total} received records`} icon={<Gauge size={18} />} tone="blue" title="The fraction of received feedback records included in sentiment analysis." action={() => onNavigate('Feedback')} />
    </section>
    <div className="dashboard-grid">    <section className="card volume-card"><div className="card-heading"><div><h2>Feedback volume</h2><p>Records collected from imported feedback</p></div><span className="chart-chip">Analyzed data</span></div><div className="chart-wrap">{volume.length ? <ResponsiveContainer width="100%" height={230}><AreaChart data={volume} margin={{ left: -20, right: 12, top: 10 }}><defs><linearGradient id="volumeFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#5270dc" stopOpacity={0.22} /><stop offset="100%" stopColor="#5270dc" stopOpacity={0.01} /></linearGradient></defs><CartesianGrid vertical={false} stroke="#e8edf3" /><XAxis dataKey="month" axisLine={false} tickLine={false} tick={{ fill: '#718096', fontSize: 13 }} /><YAxis axisLine={false} tickLine={false} tick={{ fill: '#718096', fontSize: 13 }} /><Tooltip contentStyle={{ border: '1px solid #dfe6ef', borderRadius: 9, boxShadow: '0 6px 16px #233a6614' }} /><Area type="monotone" dataKey="value" stroke="#5270dc" strokeWidth={2.5} fill="url(#volumeFill)" /></AreaChart></ResponsiveContainer> : <EmptyState title="No dated records" detail="Add or map a date column in the import wizard to see feedback volume over time." action="Review import mapping" onClick={onImport} />}</div><div className="chart-foot"><span><i className="legend-dot blue" />Feedback records</span><span className="muted">{summary?.analyzed ?? total} analyzed records</span></div></section>
      <section className="card sentiment-card"><div className="card-heading"><div><h2>Sentiment distribution</h2><p>Calculated from imported feedback</p></div><button className="icon-btn" aria-label="Explore sentiment feedback" onClick={() => onNavigate('Feedback')}><ArrowUpRight size={18} /></button></div><div className="sentiment-body"><div className="donut"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={sentiment} innerRadius={55} outerRadius={78} paddingAngle={3} dataKey="value" stroke="none">{sentiment.map(item => <Cell key={item.name} fill={item.color} />)}</Pie></PieChart></ResponsiveContainer><div className="donut-label"><strong>{total}</strong><span>records</span></div></div><div className="sentiment-legend">{sentiment.map(item => <div key={item.name}><span><i className="legend-dot" style={{ background: item.color }} />{item.name}</span><strong>{item.value}%</strong></div>)}</div></div><button className="card-link" onClick={() => onNavigate('Feedback')}>Explore customer feedback <ArrowUpRight size={15} /></button></section></div>
    <div className="lower-grid"><section className="card"><div className="card-heading"><div><h2>Top customer themes</h2><p>What imported feedback mentions most often</p></div><button className="text-button" onClick={() => onNavigate('Insights')}>View all <ArrowUpRight size={15} /></button></div><div className="theme-list">{themes.length ? themes.map((theme, index) => <ThemeRow key={theme.label ?? index} name={theme.label ?? 'Untitled theme'} count={`${theme.count ?? 0} mentions`} value={total ? Math.round((theme.count ?? 0) / total * 100) : 0} color={['#5270dc', '#8c68ca', '#d58a48', '#48a184'][index % 4]} />) : <EmptyState title="No themes yet" detail="Import feedback to generate customer themes." action="Import feedback" onClick={onImport} />}</div></section><section className="card"><div className="card-heading"><div><h2>Next best actions</h2><p>Actions based on this workspace data</p></div></div><div className="action-list"><ActionItem icon={<Target size={17} />} title={`Review ${themes.length} feature themes`} detail="Prioritize ideas with the strongest evidence" onClick={() => onNavigate('Feature Requests')} /><ActionItem icon={<FileText size={17} />} title="Generate an evidence-backed PRD" detail="Use analyzed feedback as product evidence" onClick={() => onNavigate('PRDs & User Stories')} /><ActionItem icon={<Bot size={17} />} title="Ask Product Copilot" detail="Get a grounded answer from your workspace" onClick={() => onNavigate('AI Copilot')} /></div></section></div>
    <section className="card outcome-card" aria-labelledby="outcome-title">
      <div className="card-heading">
        <div><h2 id="outcome-title">Decisions awaiting outcome</h2><p>Completed roadmap items with no recorded outcome</p></div>
        <button className="text-button" onClick={() => onNavigate('Roadmap')}>Open roadmap <ArrowUpRight size={15} /></button>
      </div>
      {outcomeError
        ? <div className="outcome-status" role="alert"><span>{outcomeError}</span><button className="button secondary" onClick={onRetryOutcomes}>Retry</button></div>
        : outcomeCount === null
          ? <p className="outcome-status" role="status">Loading roadmap outcome status…</p>
          : <p className="outcome-status">{outcomeCount === 0 ? 'No completed roadmap items are awaiting outcome measurement.' : `${outcomeCount} completed ${outcomeCount === 1 ? 'item is' : 'items are'} awaiting outcome measurement.`}</p>}
    </section>
    <div className="activity-row"><div className="activity-heading"><h2>Recent activity</h2></div><div className="activity-items">{lastImport ? <span><i className="activity-icon green"><Check size={14} /></i><strong>{lastImport.fileName}</strong> <span>· {lastImport.accepted} records imported</span><small>{lastImport.importedAt}</small></span> : <span><i className="activity-icon green"><Check size={14} /></i><strong>Feedback import status</strong> <span>· {total} records available</span><small>Current workspace</small></span>}<span><i className="activity-icon violet"><Sparkles size={14} /></i><strong>Insights refreshed</strong> <span>· {themes.length} themes analyzed</span><small>Current analysis</small></span></div></div>
    {showGuide && <QuickStartGuide onClose={() => setShowGuide(false)} onImport={onImport} onNavigate={onNavigate} />}
  </div>
}

function QuickStartGuide({ onClose, onImport, onNavigate }: { onClose: () => void; onImport: () => void; onNavigate: (page: PageKey) => void }) {
  const startImport = () => {
    onClose()
    onImport()
  }
  const goTo = (page: PageKey) => {
    onClose()
    onNavigate(page)
  }
  return <div className="overlay-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}>
    <section className="guide-dialog" role="dialog" aria-modal="true" aria-labelledby="guide-title" onKeyDown={event => { if (event.key === 'Escape') onClose() }}>
      <header className="guide-header"><div><span className="eyebrow">A simple product workflow</span><h2 id="guide-title">From customer voice to product action</h2><p>Start with evidence, then move toward a decision your team can explain.</p></div><button className="icon-btn" onClick={onClose} aria-label="Close quick start guide" autoFocus><X size={18} /></button></header>
      <div className="guide-steps">
        <article><span className="guide-step-icon"><Upload size={18} /></span><span className="guide-step-number">01</span><h3>Bring in feedback</h3><p>Upload a CSV or JSON file. Review validation before confirming the import.</p><button className="text-button" onClick={startImport}>Import feedback <ArrowUpRight size={14} /></button></article>
        <article><span className="guide-step-icon"><Lightbulb size={18} /></span><span className="guide-step-number">02</span><h3>Find the signal</h3><p>Search emerging themes, compare evidence, and inspect customer records.</p><button className="text-button" onClick={() => goTo('Insights')}>Explore insights <ArrowUpRight size={14} /></button></article>
        <article><span className="guide-step-icon"><Gauge size={18} /></span><span className="guide-step-number">03</span><h3>Make a decision</h3><p>Score opportunities transparently, then turn priorities into plans and documents.</p><button className="text-button" onClick={() => goTo('Prioritization')}>Prioritize ideas <ArrowUpRight size={14} /></button></article>
      </div>
      <footer className="guide-footer"><span>AI recommendations should be reviewed against their supporting evidence.</span><button className="button secondary" onClick={onClose}>Got it</button></footer>
    </section>
  </div>
}

function MetricCard({ label, value, detail, icon, tone, action, title }: { label: string; value: string; detail: string; icon: React.ReactNode; tone: string; action?: () => void; title?: string }) {
  const body = <><div className="metric-top"><span>{label}</span><span className="metric-icon">{icon}</span></div><strong>{value}</strong><small>{detail}</small>{action && <ArrowUpRight className="metric-arrow" size={16} />}</>
  return action ? <button className={`metric-card tone-${tone}`} onClick={action} title={title}>{body}</button> : <div className={`metric-card tone-${tone}`} title={title}>{body}</div>
}
function ThemeRow({ name, count, value, color }: { name: string; count: string; value: number; color: string }) { return <div className="theme-row"><div className="theme-name"><span className="theme-bullet" style={{ background: color }} /><div><strong>{name}</strong><small>{count}</small></div></div><div className="theme-bar"><i style={{ width: `${value}%`, background: color }} /></div><strong className="theme-value">{value}</strong></div> }
function ActionItem({ icon, title, detail, onClick }: { icon: React.ReactNode; title: string; detail: string; onClick: () => void }) { return <button className="action-item" onClick={onClick}><span className="action-icon">{icon}</span><span><strong>{title}</strong><small>{detail}</small></span><ChevronRight size={16} /></button> }

function WorkspaceFilterBar({ value, records, onChange, onReset }: {
  value: WorkspaceFilterState
  records: FeedbackRecord[]
  onChange: (field: keyof WorkspaceFilterState, value: string) => void
  onReset: () => void
}) {
  const products = [...new Set(records.map(record => record.product_id).filter((item): item is string => Boolean(item)))].sort()
  const sources = [...new Set(records.map(record => record.source).filter(Boolean))].sort()
  const segments = [...new Set(records.map(record => record.customer_segment).filter((item): item is string => Boolean(item)))].sort()
  return <section className="workspace-filter-bar" aria-label="Filter workspace evidence">
    <label><span>Product</span><select value={value.product_id} onChange={event => onChange('product_id', event.target.value)}><option value="">All products</option>{products.map(item => <option value={item} key={item}>{item}</option>)}</select></label>
    <label><span>Source</span><select value={value.source} onChange={event => onChange('source', event.target.value)}><option value="">All sources</option>{sources.map(item => <option value={item} key={item}>{item}</option>)}</select></label>
    <label><span>Sentiment</span><select value={value.sentiment} onChange={event => onChange('sentiment', event.target.value)}><option value="">All sentiments</option><option value="positive">Positive</option><option value="neutral">Neutral</option><option value="negative">Negative</option></select></label>
    <label><span>Customer segment</span><select value={value.customer_segment} onChange={event => onChange('customer_segment', event.target.value)}><option value="">All segments</option>{segments.map(item => <option value={item} key={item}>{item}</option>)}</select></label>
    <label><span>From</span><input type="date" value={value.date_from} onChange={event => onChange('date_from', event.target.value)} /></label>
    <label><span>To</span><input type="date" value={value.date_to} onChange={event => onChange('date_to', event.target.value)} /></label>
    <button className="text-button" type="button" onClick={onReset} disabled={!hasWorkspaceFilters(value)}>Clear filters</button>
  </section>
}

function ProductManagerPage({ workspaceId, overview, refreshing, onRefresh, onNavigate }: { workspaceId: string; overview: Record<string, unknown> | null; refreshing: boolean; onRefresh: () => Promise<Record<string, unknown> | null>; onNavigate: (page: PageKey) => void }) {
  const [summary, setSummary] = useState<{ role?: string; feedback_limit?: number; feedback_used?: number; workspace_count?: number; permissions?: string[] } | null>(null)
  const [runState, setRunState] = useState<{ workspaceId: string; runs: Array<{ id: string; run_id?: string; status?: string; summary?: string | Record<string, unknown>; created_at?: string }> } | null>(null)
  const [error, setError] = useState('')
  const data = overview
  const runs = runState?.workspaceId === workspaceId ? runState.runs : []
  const permissions = summary?.permissions ?? []
  const analysis = data?.summary as { received?: number; analyzed?: number; percentages?: Record<string, number> } | undefined
  const themes = (data?.themes as Array<{ label?: string; name?: string; theme?: string; count?: number }> | undefined) ?? []

  useEffect(() => {
    api.analystOverview().then(setSummary).catch(requestError => setError(requestError instanceof Error ? requestError.message : 'Unable to load analyst workspace.'))
  }, [workspaceId])
  useEffect(() => {
    if (!workspaceId) return
    api.analysisRuns(workspaceId).then(nextRuns => setRunState({ workspaceId, runs: nextRuns })).catch(requestError => setError(requestError instanceof Error ? requestError.message : 'Unable to load analysis history.'))
  }, [workspaceId, overview])

  const refresh = async () => {
    if (!workspaceId) return
    try {
      setError('')
      await onRefresh()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to refresh product insights.')
    }
  }
  const sentiment = ['positive', 'neutral', 'negative'].map(label => ({
    label,
    value: analysis?.percentages?.[label] ?? 0,
  }))

  return <div className="page">
    <PageHeader title="Product Manager dashboard" description="A focused view of customer signal, analysis history, and the tools you can use in your assigned workspace." action={<button className="button secondary" onClick={() => void refresh()} disabled={refreshing || !workspaceId}><RefreshCw size={16} className={refreshing ? 'refreshing' : ''} />{refreshing ? 'Refreshing…' : 'Refresh analysis'}</button>} />
    <div className="metric-grid">
      <MetricCard label="Feedback analyzed" value={`${summary?.feedback_used ?? 0}/${summary?.feedback_limit ?? 1000}`} detail="Role-based feedback capacity" icon={<MessageSquare size={18} />} tone="blue" action={() => onNavigate('Feedback')} />
      <MetricCard label="Assigned workspaces" value={String(summary?.workspace_count ?? 0)} detail="Workspaces available to your account" icon={<LayoutDashboard size={18} />} tone="violet" />
      <MetricCard label="Sentiment coverage" value={`${analysis?.analyzed ?? 0}`} detail="Records included in the latest analysis" icon={<Sparkles size={18} />} tone="green" action={() => onNavigate('Insights')} />
      <MetricCard label="Product permissions" value={String(permissions.length)} detail="Granted by your administrator" icon={<ShieldCheck size={18} />} tone="amber" />
    </div>
    {error && <p className="auth-error" role="alert">{error}</p>}
    <div className="dashboard-grid manager-grid">
      <section className="card manager-sentiment">
        <div className="card-heading"><div><h2>Customer sentiment</h2><p>Latest workspace analysis · {analysis?.received ?? 0} feedback records</p></div><button className="text-button" onClick={() => onNavigate('Feedback')}>Explore feedback <ArrowUpRight size={14} /></button></div>
        {sentiment.map(item => <div className="manager-sentiment-row" key={item.label}>
          <div><span>{item.label}</span><strong>{item.value}%</strong></div>
          <div className="manager-sentiment-track" role="progressbar" aria-label={`${item.label} sentiment`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={item.value}><i className={item.label} style={{ width: `${item.value}%` }} /></div>
        </div>)}
      </section>
      <section className="card manager-themes">
        <div className="card-heading"><div><h2>Leading customer themes</h2><p>Most frequent patterns in the latest analysis</p></div><button className="text-button" onClick={() => onNavigate('Insights')}>View insights <ArrowUpRight size={14} /></button></div>
        {themes.length ? <div className="theme-list">{themes.slice(0, 4).map((theme, index) => <ThemeRow key={theme.label ?? theme.name ?? theme.theme ?? index} name={theme.label ?? theme.name ?? theme.theme ?? 'Untitled theme'} count={`${theme.count ?? 0} records`} value={analysis?.received ? Math.round((theme.count ?? 0) / analysis.received * 100) : 0} color={['#5270dc', '#8c68ca', '#d58a48', '#48a184'][index % 4]} />)}</div> : <p className="manager-empty">No themes are available yet. Import feedback into an assigned workspace to start an analysis.</p>}
      </section>
    </div>
    <section className="card manager-history">
      <div className="card-heading"><div><h2>Analysis history</h2><p>Recent saved evaluations from this workspace</p></div><span className="chart-chip">{runs.length} recent runs</span></div>
      {runs.length ? <div className="manager-run-list">{runs.slice(0, 5).map(run => <article className="manager-run" key={run.id}><span className={`manager-run-status ${run.status === 'completed' ? 'complete' : ''}`}><i />{run.status ?? 'completed'}</span><strong>{typeof run.summary === 'string' ? run.summary : run.run_id ?? `Analysis ${run.id.slice(-6)}`}</strong><time>{run.created_at ? new Date(run.created_at).toLocaleString() : 'Time unavailable'}</time></article>)}</div> : <p className="manager-empty">Your saved feedback analyses will appear here.</p>}
      <div className="action-list manager-actions"><ActionItem icon={<Bot size={17} />} title="Ask Product Copilot" detail="Get evidence-grounded answers from your workspace" onClick={() => onNavigate('AI Copilot')} /><ActionItem icon={<Gauge size={17} />} title="Prioritize opportunities" detail="Compare themes using transparent scoring" onClick={() => onNavigate('Prioritization')} /><ActionItem icon={<FileText size={17} />} title="Create a product report" detail="Turn customer evidence into an executive summary" onClick={() => onNavigate('Reports')} /></div>
    </section>
    <p className="data-disclaimer">Permissions: {(permissions.length ? permissions : ['No permissions returned']).join(', ')}. Feedback limits are role-based and are not AI token quotas.</p>
  </div>
}

function parseEvaluationCsv(text: string): string[][] {
  const rows: string[][] = []
  let row: string[] = []
  let field = ''
  let quoted = false
  for (let index = 0; index < text.length; index += 1) {
    const character = text[index]
    if (quoted) {
      if (character === '"' && text[index + 1] === '"') {
        field += '"'
        index += 1
      } else if (character === '"') {
        quoted = false
      } else {
        field += character
      }
    } else if (character === '"' && !field) {
      quoted = true
    } else if (character === ',') {
      row.push(field)
      field = ''
    } else if (character === '\n' || character === '\r') {
      if (character === '\r' && text[index + 1] === '\n') index += 1
      row.push(field)
      if (row.some(value => value.trim())) rows.push(row)
      row = []
      field = ''
    } else {
      field += character
    }
  }
  if (quoted) throw new Error('The evaluation CSV contains an unclosed quoted field.')
  row.push(field)
  if (row.some(value => value.trim())) rows.push(row)
  return rows
}

function AdminPage() {
  const [analysts, setAnalysts] = useState<Array<Record<string, unknown>>>([])
  const [workspaces, setWorkspaces] = useState<Workspace[]>([])
  const [evaluationWorkspaceId, setEvaluationWorkspaceId] = useState('')
  const [qualityResult, setQualityResult] = useState<Record<string, unknown> | null>(null)
  const [qualityStatus, setQualityStatus] = useState('')
  const [summary, setSummary] = useState<{ users: number; active_users: number; analysts: number; pending_analysts: number; workspaces: number; feedback: number; audit_events: number } | null>(null)
  const [auditLogs, setAuditLogs] = useState<Array<{ action?: string; actor_id?: string; target_id?: string; details?: Record<string, unknown>; created_at?: string }>>([])
  const [databaseStatus, setDatabaseStatus] = useState<'ok' | 'unavailable' | 'unknown'>('unknown')
  const [aiStatus, setAiStatus] = useState<'ok' | 'unavailable' | 'unknown'>('unknown')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const load = useCallback(async () => {
    try {
      setRefreshing(true)
      const [nextAnalysts, nextSummary, nextAudit, health, nextWorkspaces] = await Promise.all([
        api.adminAnalysts(), api.adminOverview(), api.adminAuditLogs(), api.adminHealth(), api.listWorkspaces(),
      ])
      setAnalysts(nextAnalysts)
      setSummary(nextSummary)
      setAuditLogs(nextAudit)
      setWorkspaces(nextWorkspaces)
      setEvaluationWorkspaceId(current => current || nextWorkspaces[0]?.id || '')
      setDatabaseStatus(health.database === 'ok' ? 'ok' : 'unavailable')
      setAiStatus(health.ai_service === 'ok' ? 'ok' : 'unavailable')
      setLastUpdated(new Date())
      setStatus('')
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Unable to load administrator data.')
    } finally {
      setRefreshing(false)
    }
  }, [])
  useEffect(() => {
    const initialLoad = window.setTimeout(() => void load(), 0)
    const timer = window.setInterval(() => void load(), 30000)
    return () => {
      window.clearTimeout(initialLoad)
      window.clearInterval(timer)
    }
  }, [load])
  const update = async (id: string, action: 'approve' | 'reject') => {
    try {
      setBusy(id)
      const result = action === 'approve' ? await api.approveAnalyst(id) : await api.rejectAnalyst(id)
      await load()
      setStatus(result.notification_sent
        ? `Request ${action}d. ${result.notification_detail}`
        : `Request ${action}d, but the applicant email could not be sent: ${result.notification_detail}`)
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Unable to update product manager access.')
    } finally {
      setBusy(null)
    }
  }
  const remove = async (id: string, name: string) => {
    if (!window.confirm(`Permanently remove ${name}'s product manager account? This cannot be undone.`)) return
    try {
      setBusy(id)
      await api.removeAnalyst(id)
      await load()
      setStatus(`${name}'s account was permanently removed.`)
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Unable to remove the account.')
    } finally {
      setBusy(null)
    }
  }
  const pending = analysts.filter(item => item.status === 'pending_approval')
  const evaluateQualityFile = async (file?: File) => {
    if (!file) return
    try {
      if (!evaluationWorkspaceId) throw new Error('Select a workspace before evaluating quality.')
      if (file.size > 2 * 1024 * 1024) throw new Error('Evaluation files must be 2 MB or smaller.')
      const rows = parseEvaluationCsv(await file.text())
      if (rows.length < 2) throw new Error('Add at least one labeled feedback row to the CSV.')
      const headers = rows[0].map(value => value.trim().toLowerCase())
      const idColumn = headers.indexOf('feedback_id')
      const sentimentColumn = headers.indexOf('expected_sentiment')
      const themeColumn = headers.indexOf('expected_theme')
      const aspectsColumn = headers.indexOf('expected_aspects')
      if (idColumn < 0 || sentimentColumn < 0) throw new Error('CSV headers must include feedback_id and expected_sentiment.')
      const labels = rows.slice(1).map((values, index) => {
        const sentiment = values[sentimentColumn]?.trim().toLowerCase()
        if (!values[idColumn]?.trim() || !['positive', 'neutral', 'negative'].includes(sentiment)) {
          throw new Error(`CSV row ${index + 2} needs a feedback_id and a valid expected_sentiment.`)
        }
        return {
          feedback_id: values[idColumn].trim(),
          expected_sentiment: sentiment as 'positive' | 'neutral' | 'negative',
          ...(themeColumn >= 0 && values[themeColumn]?.trim() ? { expected_theme: values[themeColumn].trim() } : {}),
          ...(aspectsColumn >= 0 && values[aspectsColumn]?.trim()
            ? { expected_aspects: values[aspectsColumn].split(/[;|]/).map(value => value.trim()).filter(Boolean) }
            : {}),
        }
      })
      if (labels.length > 500) throw new Error('A quality evaluation can contain at most 500 labeled rows.')
      setQualityStatus('Evaluating reviewed labels…')
      setQualityResult(await api.evaluateWorkspaceQuality(evaluationWorkspaceId, labels))
      setQualityStatus('Evaluation complete. Labels are used for this request and are not saved.')
    } catch (error) {
      setQualityResult(null)
      setQualityStatus(error instanceof Error ? error.message : 'Unable to evaluate this label file.')
    }
  }
  return <div className="page admin-page">
    <PageHeader title="Admin control center" description="Review product manager access, workspace activity, and the health of connected platform services." action={<button className="button secondary" onClick={() => void load()} disabled={refreshing}><RefreshCw size={16} className={refreshing ? 'refreshing' : ''} />{refreshing ? 'Refreshing…' : 'Refresh'}</button>} />
    <div className="admin-live-strip"><span className={`admin-live-dot ${databaseStatus}`} /><strong>Database {databaseStatus === 'ok' ? 'connected' : databaseStatus === 'unavailable' ? 'unavailable' : 'status unknown'}</strong><span className="admin-live-divider">·</span><span className={`admin-live-dot ${aiStatus}`} /><strong>AI service {aiStatus === 'ok' ? 'connected' : aiStatus === 'unavailable' ? 'unavailable' : 'status unknown'}</strong><span className="admin-live-updated">{lastUpdated ? `Updated ${lastUpdated.toLocaleTimeString()}` : 'Checking platform status…'}</span><span className="admin-live-refresh">Refreshes every 30 seconds</span></div>
    <div className="metric-grid"><MetricCard label="Users" value={String(summary?.users ?? 0)} detail={`${summary?.active_users ?? 0} active accounts`} icon={<Users size={18} />} tone="blue" /><MetricCard label="Product managers" value={String(summary?.analysts ?? analysts.length)} detail="Managed role-based accounts" icon={<ShieldCheck size={18} />} tone="violet" /><MetricCard label="Pending approvals" value={String(summary?.pending_analysts ?? pending.length)} detail="Require administrator review" icon={<ShieldCheck size={18} />} tone="amber" /><MetricCard label="Workspace feedback" value={String(summary?.feedback ?? 0)} detail={`${summary?.workspaces ?? 0} workspaces`} icon={<MessageSquare size={18} />} tone="green" /></div>
    {status && <p className="auth-error" role="alert">{status}</p>}
    <section className="table-card">
      <div className="table-summary"><strong>Product manager access requests</strong><span>{pending.length} awaiting review · decisions are recorded in the audit log</span></div>
      {analysts.length ? <div className="table-scroll"><table><thead><tr><th>Name</th><th>Email</th><th>Status</th><th>Permissions</th><th>Actions</th></tr></thead><tbody>{analysts.map(item => {
        const id = String(item.id)
        const name = String(item.name ?? 'Unnamed product manager')
        const itemStatus = String(item.status ?? 'pending_approval')
        return <tr key={id}><td><strong>{name}</strong></td><td>{String(item.email ?? '')}</td><td><span className={`priority ${itemStatus === 'active' ? 'low' : itemStatus === 'pending_approval' ? 'medium' : 'high'}`}>{itemStatus.replace('_', ' ')}</span></td><td>{Array.isArray(item.permissions) && item.permissions.length ? item.permissions.join(', ') : 'Default role access'}</td><td><div className="inline-controls">{itemStatus === 'pending_approval' ? <><button className="button primary" onClick={() => void update(id, 'approve')} disabled={busy === id}>Approve</button><button className="button secondary" onClick={() => void update(id, 'reject')} disabled={busy === id}>Decline</button></> : itemStatus !== 'rejected' && <button className="button secondary" onClick={async () => {
          try {
            setBusy(id)
            await api.updateAnalystStatus(id, itemStatus === 'active' ? 'suspended' : 'active')
            await load()
          } catch (error) {
            setStatus(error instanceof Error ? error.message : 'Unable to update product manager status.')
          } finally {
            setBusy(null)
          }
        }} disabled={busy === id}>{itemStatus === 'active' ? 'Suspend' : 'Reactivate'}</button>}<button className="button danger" onClick={() => void remove(id, name)} disabled={busy === id}>Delete</button></div></td></tr>
      })}</tbody></table></div> : <EmptyState title="No product manager requests" detail="Pending and approved product manager accounts will appear here." action="Refresh" onClick={() => void load()} />}
    </section>
    <section className="card quality-scorecard">
      <div className="card-heading"><div><h2>AI quality scorecard</h2><p>Evaluate predictions against manually reviewed customer examples. Use feedback IDs from the feedback CSV; required columns are feedback_id and expected_sentiment. Theme and aspect labels are optional. The labeled file is processed for this request only.</p></div><ShieldCheck size={18} /></div>
      <div className="quality-scorecard-controls">
        <label>Workspace<select value={evaluationWorkspaceId} onChange={event => setEvaluationWorkspaceId(event.target.value)}><option value="">Select workspace</option>{workspaces.map(workspace => <option value={workspace.id} key={workspace.id}>{workspace.name}</option>)}</select></label>
        <button className="button secondary" onClick={() => downloadCsv('nexora-quality-evaluation-template.csv', [['feedback_id', 'expected_sentiment', 'expected_theme', 'expected_aspects']])}>Download CSV template</button>
        <label className="button primary quality-upload">Evaluate labeled CSV<input type="file" accept=".csv,text/csv" onChange={event => { void evaluateQualityFile(event.target.files?.[0]); event.target.value = '' }} /></label>
      </div>
      {qualityStatus && <p className={qualityResult ? 'muted' : 'auth-error'} role={qualityResult ? 'status' : 'alert'}>{qualityStatus}</p>}
      {qualityResult && <>
        <div className="quality-scorecard-metrics">
          {[['Sentiment accuracy', 'sentiment_accuracy'], ['Sentiment macro F1', 'sentiment_macro_f1'], ['Theme agreement', 'theme_agreement'], ['Aspect F1', 'aspect_f1'], ['Evidence ID integrity', 'evidence_id_integrity']].map(([label, key]) => {
            const value = qualityResult[key]
            return <div className="settings-stat" key={key}><strong>{typeof value === 'number' ? `${Math.round(value * 100)}%` : 'Not measured'}</strong><span>{label}</span></div>
          })}
        </div>
        <p className="muted">{String(qualityResult.evaluated_records ?? 0)} reviewed records · {String(qualityResult.evidence_references_checked ?? 0)} evidence references checked · {String(qualityResult.invalid_evidence_references ?? 0)} invalid references</p>
        {Array.isArray(qualityResult.limitations) && <ul className="quality-scorecard-limitations">{qualityResult.limitations.map(item => <li key={String(item)}>{String(item)}</li>)}</ul>}
      </>}
    </section>
    <section className="table-card admin-audit-table"><div className="table-summary"><strong>Recent audit activity</strong><span>{summary?.audit_events ?? 0} total events</span></div>{auditLogs.length ? <div className="table-scroll"><table><thead><tr><th>Action</th><th>Target</th><th>Details</th><th>Time</th></tr></thead><tbody>{auditLogs.slice(0, 10).map((event, index) => <tr key={`${event.action}-${event.created_at}-${index}`}><td><strong>{event.action ?? 'Unknown action'}</strong></td><td>{event.target_id ?? '—'}</td><td>{event.details && Object.keys(event.details).length ? JSON.stringify(event.details) : '—'}</td><td>{event.created_at ? new Date(event.created_at).toLocaleString() : '—'}</td></tr>)}</tbody></table></div> : <p className="muted admin-empty">No audit activity has been recorded yet.</p>}</section>
    <p className="data-disclaimer">Live token consumption is not currently recorded. Quality scores reflect only the labeled sample selected above and do not claim population-wide accuracy.</p>
  </div>
}

function PageView({ page, workspaceId, workspaceName, overview, refreshToken, feedbackFocusId, locale, onFeedbackFocusHandled, onOpenEvidence, onImport, onNavigate, onWorkspaceUpdated, onWorkspaceRefresh }: {
  page: PageKey
  workspaceId: string
  workspaceName: string
  overview: Record<string, unknown> | null
  refreshToken: number
  feedbackFocusId: string | null
  locale: Locale
  onFeedbackFocusHandled: () => void
  onOpenEvidence: (feedbackId: string) => void
  onImport: () => void
  onNavigate: (page: PageKey) => void
  onWorkspaceUpdated: (workspace: Workspace) => void
  onWorkspaceRefresh: () => Promise<Record<string, unknown> | null>
}) {
  const [records, setRecords] = useState<FeedbackRecord[]>([])
  const [loadedRecordsKey, setLoadedRecordsKey] = useState('')
  const [query, setQuery] = useState('')
  const [manualSelected, setManualSelected] = useState<FeedbackRecord | null>(null)
  const [explanation, setExplanation] = useState<Record<string, unknown> | null>(null)
  const [explanationRecordId, setExplanationRecordId] = useState<string | null>(null)
  const [recordsError, setRecordsError] = useState('')
  const [explanationError, setExplanationError] = useState('')
  const [explanationErrorRecordId, setExplanationErrorRecordId] = useState<string | null>(null)
  const [explanationBusy, setExplanationBusy] = useState(false)
  const [feedbackSort, setFeedbackSort] = useState<'date' | 'source' | 'sentiment'>('date')
  const [workspaceFilters, setWorkspaceFilters] = useState<WorkspaceFilterState>(EMPTY_WORKSPACE_FILTERS)
  const [filterResult, setFilterResult] = useState<{ key: string; overview: Record<string, unknown> | null; error: string } | null>(null)
  const filterPayload = useMemo(() => workspaceFilterPayload(workspaceFilters), [workspaceFilters])
  const filterKey = JSON.stringify(filterPayload)
  const filterablePage = ['Feedback', 'Insights', 'Feature Requests', 'Prioritization', 'AI Copilot', 'Roadmap'].includes(page)
  const filtersActive = filterablePage && hasWorkspaceFilters(workspaceFilters)
  const filterRequestKey = `${workspaceId}:${refreshToken}:${filterKey}`
  const filterResultIsCurrent = filterResult?.key === filterRequestKey
  const filteredOverview = filterResultIsCurrent ? filterResult.overview : null
  const filterError = filterResultIsCurrent ? filterResult.error : ''
  const filterLoading = filtersActive && !filterResultIsCurrent
  const filterControl = filterablePage ? <><WorkspaceFilterBar
    value={workspaceFilters}
    records={records}
    onChange={(field, value) => setWorkspaceFilters(current => ({ ...current, [field]: value }))}
    onReset={() => setWorkspaceFilters(EMPTY_WORKSPACE_FILTERS)}
  />{filtersActive && filterLoading && <p className="muted filter-status" role="status">Applying filters and recalculating the analysis…</p>}{filterError && <p className="auth-error filter-status" role="alert">{filterError}</p>}</> : null
  const recordsLoadKey = `${workspaceId}:${refreshToken}`
  const recordsLoading = loadedRecordsKey !== recordsLoadKey
  const linkedRecord = feedbackFocusId
    ? records.find(item => item.feedback_id === feedbackFocusId || item.id === feedbackFocusId) ?? null
    : null
  const selected = linkedRecord ?? manualSelected
  useEffect(() => {
    if (!workspaceId) return
    let active = true
    const loadKey = `${workspaceId}:${refreshToken}`
    api.feedback(workspaceId, 1000).then(nextRecords => {
      if (!active) return
      setRecords(nextRecords)
      setLoadedRecordsKey(loadKey)
      setRecordsError('')
    }).catch(error => {
      if (!active) return
      setRecords([])
      setLoadedRecordsKey(loadKey)
      setRecordsError(error instanceof Error ? error.message : 'Unable to load customer feedback.')
    })
    return () => { active = false }
  }, [workspaceId, refreshToken])
  useEffect(() => {
    if (!filtersActive) return
    let active = true
    api.overview(workspaceId, filterPayload).then(result => {
      if (active) setFilterResult({ key: filterRequestKey, overview: result, error: '' })
    }).catch(error => {
      if (active) setFilterResult({
        key: filterRequestKey,
        overview: null,
        error: error instanceof Error ? error.message : 'Unable to apply workspace filters.',
      })
    })
    return () => { active = false }
  }, [workspaceId, refreshToken, filtersActive, filterRequestKey, filterPayload])
  const activeOverview = filtersActive ? filteredOverview : overview
  const analyzed = new Map(((activeOverview?.records as Array<{ id: string; label?: string; theme?: string }> | undefined) ?? []).map(record => [record.id, record]))
  const selectedRecordIds = new Set(analyzed.keys())
  const visibleRecords = records
    .filter(record => !filtersActive || selectedRecordIds.has(record.id) || Boolean(record.feedback_id && selectedRecordIds.has(record.feedback_id)))
    .map(record => ({ ...record, sentiment: analyzed.get(record.id)?.label ?? record.sentiment, theme: analyzed.get(record.id)?.theme ?? record.theme }))
  const filtered = visibleRecords.filter(record => record.text.toLowerCase().includes(query.toLowerCase()))
    .sort((left, right) => feedbackSort === 'date'
      ? (right.timestamp ?? '').localeCompare(left.timestamp ?? '')
      : feedbackSort === 'source'
        ? left.source.localeCompare(right.source)
        : (left.sentiment ?? '').localeCompare(right.sentiment ?? ''))
  const summary = activeOverview?.summary as { received?: number; analyzed?: number } | undefined
  const themes = (activeOverview?.themes as AnalyzedTheme[] | undefined) ?? []
  const explainSelected = async () => {
    if (!selected) return
    try {
      setExplanationBusy(true)
      setExplanationError('')
      const result = await api.explain(workspaceId, { record_id: selected.id, text: selected.text, label: selected.sentiment })
      setExplanation(result)
      setExplanationRecordId(selected.id)
    } catch (error) {
      setExplanationError(error instanceof Error ? error.message : 'Unable to explain this feedback label.')
      setExplanationErrorRecordId(selected.id)
    } finally {
      setExplanationBusy(false)
    }
  }
  if (filtersActive && !activeOverview) return <div className="page">
    <PageHeader title={page} description="Workspace-level filters are applied consistently to this page." />
    {filterControl}
    <div className="card empty-page" role={filterError ? 'alert' : 'status'}><h2>{filterError ? 'Unable to apply filters' : 'Updating filtered analysis'}</h2><p>{filterError || 'Sentiment filters require a fresh analysis of the selected feedback so counts and evidence stay aligned.'}</p></div>
  </div>
  if (page === 'Feedback') return <div className="page"><PageHeader title="Customer Feedback" description="Browse and verify original feedback records from this workspace." action={<div className="inline-controls"><button className="button secondary" disabled={!filtered.length} onClick={() => downloadCsv('nexora-customer-feedback.csv', [['Feedback ID', 'Feedback', 'Sentiment', 'Theme', 'Source', 'Feedback date', 'Modified', 'Rating', 'Product ID', 'Customer segment'], ...filtered.map(record => [record.id, record.text, record.sentiment ?? '', record.theme ?? '', record.source, record.timestamp ?? '', record.modified_at ?? '', record.rating ?? '', record.product_id ?? '', record.customer_segment ?? ''])])}><Download size={16} />Export feedback CSV</button><button className="button primary" onClick={onImport}><Upload size={17} />Import feedback</button></div>} />{filterControl}{recordsError && <p className="auth-error" role="alert">{recordsError}</p>}{feedbackFocusId && !recordsLoading && !linkedRecord && !recordsError && <p className="auth-error" role="status">The cited feedback record {feedbackFocusId} is not available in this workspace.</p>}<div className="filter-bar"><label className="input-wrap"><Search size={17} /><span className="sr-only">Search feedback</span><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search imported feedback" /></label><label className="filter-select"><span>Sort by</span><select value={feedbackSort} onChange={event => setFeedbackSort(event.target.value as typeof feedbackSort)}><option value="date">Newest date</option><option value="source">Source A–Z</option><option value="sentiment">Sentiment</option></select></label><button className="text-button reset" onClick={() => setQuery('')}>Reset search</button></div><div className="table-card"><div className="table-summary"><strong>{filtered.length} of {summary?.received ?? visibleRecords.length} matching records</strong><span>{records.length ? 'Persisted workspace feedback' : 'Import feedback to begin'}</span></div>{records.length ? <div className="table-scroll"><table><thead><tr><th>Feedback</th><th>Sentiment</th><th>Theme</th><th>Product</th><th>Source</th><th>Feedback date</th><th>Modified</th></tr></thead><tbody>{filtered.length ? filtered.map(record => <tr key={record.id}><td><button className="feedback-open" onClick={() => { setManualSelected(record); onFeedbackFocusHandled(); setExplanation(null); setExplanationRecordId(null); setExplanationError(''); setExplanationErrorRecordId(null) }} aria-label={`View feedback from ${record.source}: ${record.text.slice(0, 100)}`}><strong className="feedback-preview">{record.text}</strong></button></td><td><SentimentBadge value={record.sentiment ?? 'Unanalyzed'} /></td><td><span className="tag">{record.theme ?? 'General feedback'}</span></td><td>{record.product_id ?? '—'}</td><td>{record.source}</td><td>{record.timestamp ? new Date(record.timestamp).toLocaleDateString() : '—'}</td><td>{record.modified_at ? new Date(record.modified_at).toLocaleString() : '—'}</td></tr>) : <tr><td colSpan={7}><p className="table-empty">No feedback matches the selected filters or search. Try another filter or clear filters.</p></td></tr>}</tbody></table></div> : <EmptyState title="No feedback yet" detail="Import a CSV or JSON file to make this page useful." action="Import feedback" onClick={onImport} />}</div>{selected && <div className="detail-panel"><div className="panel-head"><div><span className="eyebrow">Original customer feedback</span><h2>Feedback detail</h2></div><button className="icon-btn" onClick={() => { setManualSelected(null); onFeedbackFocusHandled() }} aria-label="Close detail"><X size={18} /></button></div><blockquote>“{selected.text}”</blockquote><div className="detail-meta"><SentimentBadge value={selected.sentiment ?? 'Unanalyzed'} /><span className="tag">{selected.theme ?? 'General feedback'}</span><span>{selected.source} · Modified {selected.modified_at ? new Date(selected.modified_at).toLocaleString() : 'unknown'}</span></div><button className="button secondary" onClick={explainSelected} disabled={explanationBusy}>{explanationBusy ? 'Explaining…' : 'Why this label?'} <Sparkles size={15} /></button>{explanationError && explanationErrorRecordId === selected.id && <p className="auth-error" role="alert">{explanationError}</p>}{explanation && explanationRecordId === selected.id && <div className="ai-note"><Sparkles size={16} /><div><strong>Label contribution explanation</strong><p>{String(explanation.explanation ?? explanation.detail ?? 'No explanation was returned.')}</p></div></div>}</div>}</div>
  if (page === 'Insights') return <InsightsPage overview={activeOverview} themes={themes} records={visibleRecords} recordsLoading={recordsLoading} recordsError={recordsError} empty={!summary?.analyzed} onImport={onImport} filterControl={filterControl} />
  if (page === 'Feature Requests') return <DataPage title="Pain-point clusters" description="Automatically grouped feedback can reveal recurring problems, but is not proof of an explicit feature request. Review linked records before treating a theme as a request." themes={themes} records={visibleRecords} recordsLoading={recordsLoading} recordsError={recordsError} empty={!summary?.analyzed} onImport={onImport} filterControl={filterControl} />
  if (page === 'Prioritization') return <PrioritizationPage workspaceId={workspaceId} themes={themes} records={visibleRecords} recordsLoading={recordsLoading} recordsError={recordsError} empty={!summary?.analyzed} onImport={onImport} filterControl={filterControl} workspaceFilters={filterPayload} />
  if (page === 'AI Copilot') return <CopilotErrorBoundary><CopilotPage
    key={workspaceId}
    workspaceId={workspaceId}
    workspaceName={workspaceName}
    overview={activeOverview}
    records={visibleRecords}
    locale={locale}
    filterControl={filterControl}
    workspaceFilters={filterPayload}
    feedbackState={recordsLoading ? 'loading' : recordsError ? 'error' : visibleRecords.length ? 'ready' : 'empty'}
    feedbackError={recordsError}
    onOpenEvidence={onOpenEvidence}
    onImport={onImport}
    onNavigate={onNavigate}
  /></CopilotErrorBoundary>
  if (page === 'PRDs & User Stories') return <PrdPage workspaceId={workspaceId} overview={overview} empty={!summary?.analyzed} onImport={onImport} onOpenEvidence={onOpenEvidence} />
  if (page === 'Roadmap') return <RoadmapPage workspaceId={workspaceId} themes={themes} records={visibleRecords} recordsLoading={recordsLoading} recordsError={recordsError} empty={!summary?.analyzed} onImport={onImport} filterControl={filterControl} workspaceFilters={filterPayload} />
  if (page === 'Reports') return <ReportsPage workspaceId={workspaceId} empty={!summary?.analyzed} analysisId={String((activeOverview?.run as { run_id?: string } | undefined)?.run_id ?? '')} onOpenEvidence={onOpenEvidence} onImport={onImport} />
  if (page === 'Settings') return <WorkspaceSettingsPage workspaceId={workspaceId} onWorkspaceUpdated={onWorkspaceUpdated} onWorkspaceRefresh={onWorkspaceRefresh} />
  return <GenericPage page={page} description="Manage workspace data and product decisions." onImport={onImport} />
}

class CopilotErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, _info: ErrorInfo) {
    console.error('Copilot response rendering failed', error)
  }

  render() {
    if (this.state.error) {
      return <div className="page"><section className="card copilot-render-error" role="alert">
        <span className="eyebrow">Copilot display error</span>
        <h2>This response could not be displayed</h2>
        <p>The analysis screen hit an unexpected rendering error. Reload the page and retry; if it happens again, share the browser console error with support.</p>
        <button className="button secondary" onClick={() => window.location.reload()}>Reload Copilot</button>
      </section></div>
    }
    return this.props.children
  }
}

function EmptyState({ title, detail, action, onClick }: { title: string; detail: string; action: string; onClick: () => void }) {
  return <div className="empty-state"><div className="empty-illustration"><Sparkles size={24} /></div><h2>{title}</h2><p>{detail}</p><button className="button primary" onClick={onClick}><Upload size={16} />{action}</button></div>
}

function themeTitle(item: AnalyzedTheme) {
  return item.name ?? item.theme ?? item.label ?? 'Untitled theme'
}

function themeEvidenceIds(themes: AnalyzedTheme[], title: string, themeId?: string) {
  const byId = themeId ? themes.find(item => item.theme_id === themeId) : undefined
  const theme = byId ?? themes.find(item => themeTitle(item) === title)
  return theme?.record_ids ?? []
}

function scoreDraftKey(theme: AnalyzedTheme, scope = '') {
  return `${scope}:${theme.theme_id ?? themeTitle(theme)}:${theme.record_ids?.length ?? theme.count ?? 0}`
}

function DataPage({ title, description, themes, records, recordsLoading, recordsError, empty, onImport, filterControl }: {
  title: string
  description: string
  themes: AnalyzedTheme[]
  records: FeedbackRecord[]
  recordsLoading: boolean
  recordsError: string
  empty: boolean
  onImport: () => void
  filterControl: React.ReactNode
}) {
  const [query, setQuery] = useState('')
  const [signalFilter, setSignalFilter] = useState<'all' | 'above' | 'below'>('all')
  const [sortOrder, setSortOrder] = useState<'evidence' | 'alphabetical'>('evidence')
  const [evidenceDialog, setEvidenceDialog] = useState<{ title: string; ids: string[] } | null>(null)
  const total = themes.reduce((sum, item) => sum + (item.count ?? 0), 0)
  const medianEvidence = useMemo(() => {
    const counts = themes.map(item => item.count ?? 0).sort((first, second) => first - second)
    if (!counts.length) return 0
    const middle = Math.floor(counts.length / 2)
    return counts.length % 2 ? counts[middle] : ((counts[middle - 1] + counts[middle]) / 2)
  }, [themes])
  const filteredThemes = useMemo(() => {
    const filtered = themes.filter(item => {
      const name = themeTitle(item)
      const count = item.count ?? 0
      return name.toLowerCase().includes(query.trim().toLowerCase())
        && (signalFilter === 'all' || (signalFilter === 'above' ? count >= medianEvidence : count < medianEvidence))
    })
    return filtered.sort((first, second) => sortOrder === 'alphabetical'
      ? themeTitle(first).localeCompare(themeTitle(second))
      : (second.count ?? 0) - (first.count ?? 0))
  }, [themes, query, signalFilter, sortOrder, medianEvidence])
  const exportThemes = () => downloadCsv('nexora-pain-point-clusters.csv', [
    ['Automatically grouped theme', 'Feedback records', 'Share of feedback (%)', 'Evidence record IDs'],
    ...themes.map(item => {
      const name = themeTitle(item)
      const percentage = item.percentage ?? (total ? Math.round(((item.count ?? 0) / total) * 100) : 0)
      return [name, item.count ?? 0, percentage, (item.record_ids ?? []).join('; ')]
    }),
  ])
  return <div className="page">
    <PageHeader title={title} description={description} action={!empty && themes.length ? <button className="button secondary" onClick={exportThemes}><Download size={16} />Export themes CSV</button> : undefined} />
    {filterControl}
    {empty ? <EmptyState title="No insights yet" detail="Import customer feedback and run the workspace analysis to populate this page." action="Import feedback" onClick={onImport} /> : <>
      <div className="theme-toolbar"><label className="input-wrap"><Search size={17} /><span className="sr-only">Search themes</span><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search themes and ideas" /></label><label className="filter-select"><span>Signal</span><select value={signalFilter} onChange={event => setSignalFilter(event.target.value as typeof signalFilter)}><option value="all">All signals</option><option value="above">At or above median evidence</option><option value="below">Below median evidence</option></select></label><label className="filter-select"><span>Sort by</span><select value={sortOrder} onChange={event => setSortOrder(event.target.value as typeof sortOrder)}><option value="evidence">Most evidence</option><option value="alphabetical">Name A–Z</option></select></label></div>
      {filteredThemes.length ? <div className="insights-grid">{filteredThemes.map((item, index) => {
        const name = themeTitle(item)
        const ids = item.record_ids ?? []
        const percentage = item.percentage ?? (total ? Math.round(((item.count ?? 0) / total) * 100) : 0)
        return <article className="card insight-card" key={item.theme_id ?? name}>
          <div className={`insight-symbol symbol-${index % 4}`}><Lightbulb size={18} /></div>
          <h2><button className="theme-evidence-title" type="button" disabled={!ids.length} onClick={() => setEvidenceDialog({ title: `${name} feedback`, ids })}>{name}</button></h2>
          <button className="theme-evidence-count" type="button" disabled={!ids.length} onClick={() => setEvidenceDialog({ title: `${name} feedback`, ids })}>{item.count ?? 0} associated records · View feedback</button>
          <div className="insight-foot"><span className="tag">{percentage}% of feedback</span><span className="muted">Automatic theme</span></div>
        </article>
      })}</div> : <div className="card filtered-empty"><h2>No matching themes</h2><p>Try a different search or signal filter.</p><button className="button secondary" onClick={() => { setQuery(''); setSignalFilter('all') }}>Clear filters</button></div>}
      <p className="data-disclaimer">Themes are generated from workspace feedback. Review supporting evidence before making a product decision.</p>
    </>}
    {evidenceDialog && <FeedbackEvidenceDialog title={evidenceDialog.title} ids={evidenceDialog.ids} records={records} recordsLoading={recordsLoading} recordsError={recordsError} onClose={() => setEvidenceDialog(null)} />}
  </div>
}

function FeedbackEvidenceDialog({ title, ids, records, recordsLoading, recordsError, onClose }: {
  title: string
  ids: string[]
  records: FeedbackRecord[]
  recordsLoading: boolean
  recordsError: string
  onClose: () => void
}) {
  const uniqueIds = [...new Set(ids)]
  const evidenceById = new Map(records.flatMap(record => [
    [record.id, record] as const,
    ...(record.feedback_id ? [[record.feedback_id, record] as const] : []),
  ]))
  const dialogRecords = uniqueIds.map(id => evidenceById.get(id)).filter((record): record is FeedbackRecord => Boolean(record))
  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [onClose])
  return <div className="insight-evidence-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}>
    <section className="insight-evidence-dialog" role="dialog" aria-modal="true" aria-labelledby="insight-evidence-title">
      <header className="insight-evidence-header"><div><span className="eyebrow">Analysis evidence</span><h2 id="insight-evidence-title">{title}</h2><p>{uniqueIds.length} linked records from this analysis</p></div><button className="icon-btn" type="button" onClick={onClose} aria-label="Close feedback evidence" autoFocus><X size={18} /></button></header>
      <div className="insight-evidence-list">
        {recordsLoading ? <p role="status">Loading workspace feedback…</p>
          : recordsError ? <p className="auth-error" role="alert">{recordsError}</p>
            : dialogRecords.length ? dialogRecords.map(record => <article className="insight-evidence-record" key={record.id}>
              <blockquote>“{record.text}”</blockquote>
              <div className="detail-meta"><SentimentBadge value={record.sentiment ?? 'Unanalyzed'} /><span className="tag">{record.theme ?? 'General feedback'}</span><span>{record.source}{record.timestamp ? ` · ${new Date(record.timestamp).toLocaleDateString()}` : ''}</span></div>
            </article>)
              : <p className="manager-empty">No matching feedback records were found in this workspace.</p>}
        {!recordsLoading && !recordsError && dialogRecords.length < uniqueIds.length && dialogRecords.length > 0 && <p className="insight-evidence-note">Showing {dialogRecords.length} of {uniqueIds.length} linked records. Some records are no longer available in this workspace.</p>}
      </div>
    </section>
  </div>
}

function InsightsPage({ overview, themes, records, recordsLoading, recordsError, empty, onImport, filterControl }: {
  overview: Record<string, unknown> | null
  themes: Array<{ name?: string; theme?: string; label?: string; count?: number }>
  records: FeedbackRecord[]
  recordsLoading: boolean
  recordsError: string
  empty: boolean
  onImport: () => void
  filterControl: React.ReactNode
}) {
  const [evidenceDialog, setEvidenceDialog] = useState<{ title: string; ids: string[] } | null>(null)
  const [trendGranularity, setTrendGranularity] = useState<'day' | 'week' | 'month'>('week')
  const summary = overview?.summary as { received?: number; analyzed?: number; percentages?: Record<string, number>; counts?: Record<string, number> } | undefined
  const insights = (overview?.insights as Array<{ type?: string; title?: string; detail?: string; evidence_ids?: string[]; confidence?: string }> | undefined) ?? []
  const aspects = (overview?.aspects as Array<{ aspect?: string; mentions?: number; negative_share?: number; evidence_ids?: string[] }> | undefined) ?? []
  const trends = overview?.trends as Record<string, Array<{ bucket: string; count: number; positive_pct: number; negative_pct: number; low_confidence?: boolean }>> | undefined
  const trendRows = trends?.[trendGranularity] ?? []
  const total = summary?.analyzed ?? 0
  const sentiment = [
    { name: 'Positive', value: summary?.percentages?.positive ?? 0, color: '#218565' },
    { name: 'Neutral', value: summary?.percentages?.neutral ?? 0, color: '#8795a8' },
    { name: 'Negative', value: summary?.percentages?.negative ?? 0, color: '#be4f5c' },
  ]
  const latestRun = (overview?.run as { created_at?: string; pipeline_version?: string; sentiment_backend?: string } | undefined)

  if (empty) return <div className="page"><PageHeader title="Customer Insights" description="Evidence-led patterns and sentiment from the feedback in this workspace." />{filterControl}<EmptyState title="No analyzed customer signal yet" detail="Import feedback to calculate themes, sentiment, and evidence-backed insights." action="Import feedback" onClick={onImport} /></div>

  return <div className="page">
    <PageHeader title="Customer Insights" description="Observed and inferred patterns from the latest backend analysis. Review the evidence before making product decisions." />
    {filterControl}
    <div className="metric-grid">
      <MetricCard label="Analyzed records" value={String(total)} detail={`${summary?.received ?? total} received in this analysis`} icon={<MessageSquare size={18} />} tone="blue" title="Feedback records included in the current analysis." />
      <MetricCard label="Positive signal" value={`${summary?.percentages?.positive ?? 0}%`} detail={`${summary?.counts?.positive ?? 0} records`} icon={<Smile size={18} />} tone="green" title="Share classified positive; this is a label, not a calibrated probability." />
      <MetricCard label="Negative signal" value={`${summary?.percentages?.negative ?? 0}%`} detail={`${summary?.counts?.negative ?? 0} records`} icon={<Frown size={18} />} tone="amber" title="Share classified negative; inspect linked feedback before inferring causes." />
      <MetricCard label="Theme groups" value={String(themes.length)} detail="Automatically grouped feedback" icon={<Lightbulb size={18} />} tone="blue" title="Number of theme groups returned by the latest analysis." />
    </div>
    <section className="card insights-trend-card">
      <div className="report-trend-heading"><div><h2>Sentiment over time</h2><p>Share of classified feedback in each dated interval</p></div><div className="report-trend-controls">{(['day', 'week', 'month'] as const).map(granularity => <button key={granularity} className={trendGranularity === granularity ? 'active' : ''} onClick={() => setTrendGranularity(granularity)} aria-pressed={trendGranularity === granularity}>{granularity}</button>)}</div></div>
      {trendRows.length ? <div className="insights-trend-chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={trendRows} margin={{ left: 0, right: 12, top: 10, bottom: 4 }}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="bucket" tick={{ fontSize: 10 }} /><YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 10 }} /><Tooltip formatter={(value) => [`${value}%`, '']} /><Line type="monotone" dataKey="positive_pct" name="Positive" stroke="#059669" strokeWidth={2.5} dot={{ r: 3 }} /><Line type="monotone" dataKey="negative_pct" name="Negative" stroke="#e11d48" strokeWidth={2.5} dot={{ r: 3 }} /></LineChart></ResponsiveContainer></div>
        : <p className="muted insights-trend-empty">No dated records are available for this interval. Map a date column during import to enable the trend.</p>}
    </section>
    <section className="insights-signal-grid">
      <article className="card insights-mix">
        <div className="card-heading"><div><h2>Sentiment mix</h2><p>Classifier output for analyzed records</p></div><span className="chart-chip">{total} records</span></div>
        <div className="insights-mix-body"><div className="insights-donut"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={sentiment} dataKey="value" nameKey="name" innerRadius={45} outerRadius={66} paddingAngle={3} stroke="none">{sentiment.map(item => <Cell key={item.name} fill={item.color} />)}</Pie></PieChart></ResponsiveContainer><div className="donut-label"><strong>{total}</strong><span>analyzed</span></div></div><div className="insights-mix-legend">{sentiment.map(item => <div key={item.name}><span><i className="legend-dot" style={{ background: item.color }} />{item.name}</span><strong>{item.value}%</strong></div>)}</div></div>
      </article>
      <article className="card aspect-signal">
        <div className="card-heading"><div><h2>Areas with negative mentions</h2><p>Sorted by negative share in aspect analysis</p></div></div>
        {aspects.length ? [...aspects].sort((a, b) => (b.negative_share ?? 0) - (a.negative_share ?? 0)).slice(0, 5).map(aspect => {
          const ids = aspect.evidence_ids ?? []
          return <button
            className="aspect-signal-row"
            key={aspect.aspect}
            type="button"
            disabled={!ids.length}
            aria-label={`View ${ids.length} feedback records mentioning ${aspect.aspect ?? 'this area'}`}
            onClick={() => setEvidenceDialog({ title: `${aspect.aspect ?? 'Area'} mentions`, ids })}
          ><div><strong>{aspect.aspect ?? 'Uncategorized'}</strong><span>{aspect.mentions ?? 0} mentions</span></div>{(aspect.mentions ?? 0) < 5
            ? <span className="aspect-small-sample">n too small</span>
            : <><div className="aspect-signal-track" role="progressbar" aria-label={`${aspect.aspect ?? 'Aspect'} negative share`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((aspect.negative_share ?? 0) * 100)}><i style={{ width: `${Math.min(100, Math.max(0, (aspect.negative_share ?? 0) * 100))}%` }} /></div><b>{Math.round((aspect.negative_share ?? 0) * 100)}%</b></>}</button>
        }) : <p className="manager-empty">No aspect-level sentiment signals were returned.</p>}
      </article>
    </section>
    <section className="card insight-evidence-section">
      <div className="card-heading"><div><h2>Analysis findings</h2><p>Insights and confidence labels returned by the analysis service</p></div><span className="chart-chip">{insights.length} findings</span></div>
      {insights.length ? <div className="insights-evidence-grid">{insights.map((item, index) => {
        const ids = item.evidence_ids ?? []
        return <article className="insights-evidence-card" key={`${item.type}-${item.title}-${index}`}><div className="insights-evidence-meta"><span className={`insight-type ${item.type === 'observed' ? 'observed' : 'inferred'}`}>{item.type === 'observed' ? 'Observed' : 'Inferred'}</span><span className={`confidence-chip ${item.confidence ?? 'low'}`}>{item.confidence ?? 'Unrated'} confidence</span></div><h3>{item.title ?? 'Untitled finding'}</h3><details className="finding-why"><summary>Why this finding?</summary><p>{item.detail ?? 'No supporting detail was provided.'}</p><small>Confidence labels use evidence-count heuristics and are not calibrated probabilities.</small></details>{ids.length ? <button className="insight-evidence-open" type="button" onClick={() => setEvidenceDialog({ title: item.title ?? 'Finding evidence', ids })}>{ids.length} supporting records · View feedback</button> : <small>No linked feedback records</small>}</article>
      })}</div> : <p className="manager-empty">No findings met the analysis thresholds for this run.</p>}
    </section>
    <div className="insights-run-note">{latestRun?.sentiment_backend ? `Sentiment engine: ${latestRun.sentiment_backend}` : 'Analysis source: workspace AI service'}{latestRun?.created_at ? ` · Updated ${new Date(latestRun.created_at).toLocaleString()}` : ''}{latestRun?.pipeline_version ? ` · Pipeline ${latestRun.pipeline_version}` : ''}</div>
    {evidenceDialog && <FeedbackEvidenceDialog title={evidenceDialog.title} ids={evidenceDialog.ids} records={records} recordsLoading={recordsLoading} recordsError={recordsError} onClose={() => setEvidenceDialog(null)} />}
  </div>
}

function PrioritizationPage({ workspaceId, themes, records, recordsLoading, recordsError, empty, onImport, filterControl, workspaceFilters }: {
  workspaceId: string
  themes: AnalyzedTheme[]
  records: FeedbackRecord[]
  recordsLoading: boolean
  recordsError: string
  empty: boolean
  onImport: () => void
  filterControl: React.ReactNode
  workspaceFilters: WorkspaceFilters
}) {
  const [scores, setScores] = useState<RankedOpportunity[]>([])
  const [runs, setRuns] = useState<Array<{ id: string; request: Record<string, unknown>; result: Record<string, unknown>; filters?: WorkspaceFilters; created_at?: string }>>([])
  const [historyError, setHistoryError] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [framework, setFramework] = useState<'rice' | 'weighted'>('rice')
  const [evidenceDialog, setEvidenceDialog] = useState<{ title: string; ids: string[] } | null>(null)
  const [scoreDrafts, setScoreDrafts] = useState<Record<string, ScoringDraft>>({})
  const [scoresScopeKey, setScoresScopeKey] = useState(JSON.stringify(workspaceFilters))
  const scoreScopeKey = JSON.stringify(workspaceFilters)
  const visibleScores = scoresScopeKey === scoreScopeKey ? scores : []
  const getScoreDraft = (theme: AnalyzedTheme): ScoringDraft => scoreDrafts[scoreDraftKey(theme, scoreScopeKey)] ?? {
    reach: String(theme.count ?? 0),
    impact: '',
    confidence: '',
    effort: '',
    reachSource: '',
    impactSource: '',
    confidenceSource: '',
    effortSource: '',
    assumptions: `Reach starts from ${theme.count ?? 0} linked feedback records; verify against the active customer population.`,
  }
  const updateScoreDraft = (theme: AnalyzedTheme, field: keyof ScoringDraft, value: string) => {
    const key = scoreDraftKey(theme, scoreScopeKey)
    setScoreDrafts(current => ({ ...current, [key]: { ...getScoreDraft(theme), [field]: value } }))
  }
  const loadRuns = useCallback(async () => {
    try {
      const currentScopeKey = JSON.stringify(workspaceFilters)
      const nextRuns = await api.prioritizationRuns(workspaceId)
      const matchingRuns = nextRuns.filter(run => JSON.stringify(run.filters ?? {}) === JSON.stringify(workspaceFilters))
      setRuns(matchingRuns)
      setHistoryError('')
      setScores(Array.isArray(matchingRuns[0]?.result.ranked) ? matchingRuns[0].result.ranked as RankedOpportunity[] : [])
      setScoresScopeKey(currentScopeKey)
      setFramework(matchingRuns[0]?.request.framework ? 'weighted' : 'rice')
    } catch (requestError) {
      setHistoryError(requestError instanceof Error ? requestError.message : 'Unable to load saved prioritization runs.')
    }
  }, [workspaceId, workspaceFilters])
  useEffect(() => {
    if (!workspaceId) return
    const initialLoad = window.setTimeout(() => void loadRuns(), 0)
    return () => window.clearTimeout(initialLoad)
  }, [workspaceId, workspaceFilters, loadRuns])
  const score = async () => {
    if (!themes.length) return
    const opportunities = themes.map((item, index) => {
      const draft = getScoreDraft(item)
      const values = {
        reach: Number(draft.reach),
        impact: Number(draft.impact),
        confidence: Number(draft.confidence),
        effort: Number(draft.effort),
      }
      return { item, draft, index, values }
    })
    const invalid = opportunities.find(({ draft, values }) =>
      !draft.reach.trim() || !draft.impact.trim() || !draft.confidence.trim() || !draft.effort.trim()
      || !draft.reachSource.trim() || !draft.impactSource.trim() || !draft.confidenceSource.trim() || !draft.effortSource.trim()
      || !Object.values(values).every(Number.isFinite)
      || values.reach < 0 || values.impact <= 0 || values.impact > 3
      || values.confidence < 0 || values.confidence > 1 || values.effort <= 0
    )
    if (invalid) {
      setStatus(`Complete valid RICE inputs and add a source note for reach, impact, confidence, and effort for "${themeTitle(invalid.item)}" before calculating.`)
      return
    }
    try {
      setBusy(true)
      setStatus('')
      const result = await api.score(workspaceId, {
        opportunities: opportunities.map(({ item, draft, index, values }) => ({
          id: item.theme_id ?? `theme-${index + 1}`,
          title: themeTitle(item),
          ...values,
          input_sources: {
            reach: draft.reachSource.trim(),
            impact: draft.impactSource.trim(),
            confidence: draft.confidenceSource.trim(),
            effort: draft.effortSource.trim(),
          },
          assumptions: [draft.assumptions.trim() || draft.reachSource.trim()],
          dependencies: [],
        })),
        ...(framework === 'weighted' ? { framework: { name: 'Customer impact weighted', criteria: [
          { key: 'reach', label: 'Reach', weight: 0.35, scale_max: 100 },
          { key: 'impact', label: 'Impact', weight: 0.4, scale_max: 3 },
          { key: 'confidence', label: 'Confidence', weight: 0.25, scale_max: 1 },
        ] } } : {}),
        filters: workspaceFilters,
      })
      setScores(Array.isArray(result.ranked) ? result.ranked : [])
      setScoresScopeKey(scoreScopeKey)
      await loadRuns()
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Unable to score opportunities.')
    } finally {
      setBusy(false)
    }
  }
  const chooseRun = (run: typeof runs[number]) => {
    const ranked = run.result.ranked
    setScores(Array.isArray(ranked) ? ranked as RankedOpportunity[] : [])
    setScoresScopeKey(scoreScopeKey)
    setFramework(run.request.framework ? 'weighted' : 'rice')
  }
  const exportScores = () => downloadCsv('nexora-prioritized-opportunities.csv', [
    ['Opportunity', 'Reach', 'Impact', 'Confidence (%)', 'Effort', 'Score', 'Rank', 'Reach source', 'Impact source', 'Confidence source', 'Effort source', 'Evidence record IDs', 'Warnings'],
    ...visibleScores.map(item => [
      item.title ?? 'Untitled opportunity',
      item.components?.reach ?? '',
      item.components?.impact ?? '',
      item.components?.confidence != null ? Math.round(item.components.confidence * 100) : '',
      item.components?.effort ?? '',
      item.score ?? '',
      item.rank ?? '',
      item.input_sources?.reach ?? '',
      item.input_sources?.impact ?? '',
      item.input_sources?.confidence ?? '',
      item.input_sources?.effort ?? '',
      themeEvidenceIds(themes, item.title ?? '', item.id).join('; '),
      item.warnings?.join('; ') ?? '',
    ]),
  ])
  return <div className="page">
    <PageHeader title="Prioritize Opportunities" description="Compare evidence-backed opportunities using transparent, configurable scoring." action={!empty ? <div className="inline-controls"><button className="button secondary" onClick={exportScores} disabled={!visibleScores.length}><Download size={16} />Export scores CSV</button><button className="button primary" onClick={() => void score()} disabled={busy}>{busy ? 'Calculating…' : 'Calculate scores'} <Gauge size={16} /></button></div> : undefined} />
    {filterControl}
    {historyError && <p className="auth-error" role="alert">{historyError}</p>}
    {runs.length > 0 && <section className="report-history"><div className="report-history-head"><div><h2>Saved scoring runs</h2><p>Backend results are available across sessions</p></div><span className="chart-chip">{runs.length} runs</span></div><div className="report-history-list">{runs.map(run => <button className="report-history-item" key={run.id} onClick={() => chooseRun(run)}><span className="report-history-icon"><Gauge size={16} /></span><span><strong>{Array.isArray(run.result.ranked) ? `${run.result.ranked.length} ranked opportunities` : 'Scoring run'}</strong><small>{run.created_at ? new Date(run.created_at).toLocaleString() : 'Saved run'}</small></span><ChevronRight size={16} /></button>)}</div></section>}
    {!empty && themes.length > 0 && <section className="card scoring-inputs">
      <div className="card-heading"><div><h2>Review scoring inputs</h2><p>Reach starts from the matching feedback count. Add estimates and a source note before calculating; scores remain provisional until independently validated.</p></div><span className="chart-chip">{themes.length} opportunities</span></div>
      <div className="scoring-input-list">{themes.map(theme => {
        const draft = getScoreDraft(theme)
        const name = themeTitle(theme)
        return <article className="scoring-input-card" key={scoreDraftKey(theme, scoreScopeKey)}>
          <div className="scoring-input-heading"><div><strong>{name}</strong><small>{theme.count ?? 0} linked records · reach is an evidence-count proxy</small></div><span className="priority medium">Needs review</span></div>
          <div className="score-input-grid">
              <label>Reach (customers)<input type="number" min="0" step="1" value={draft.reach} onChange={event => updateScoreDraft(theme, 'reach', event.target.value)} /><input aria-label={`${name} reach source`} value={draft.reachSource} onChange={event => updateScoreDraft(theme, 'reachSource', event.target.value)} placeholder="Reach source or estimate basis" /></label>
              <label>Impact (1–3)<input type="number" min="0.1" max="3" step="0.1" value={draft.impact} onChange={event => updateScoreDraft(theme, 'impact', event.target.value)} placeholder="Required" /><input aria-label={`${name} impact source`} value={draft.impactSource} onChange={event => updateScoreDraft(theme, 'impactSource', event.target.value)} placeholder="Impact source or estimate basis" /></label>
              <label>Confidence (0–1)<input type="number" min="0" max="1" step="0.05" value={draft.confidence} onChange={event => updateScoreDraft(theme, 'confidence', event.target.value)} placeholder="Required" /><input aria-label={`${name} confidence source`} value={draft.confidenceSource} onChange={event => updateScoreDraft(theme, 'confidenceSource', event.target.value)} placeholder="Confidence source or estimate basis" /></label>
              <label>Effort (person-weeks)<input type="number" min="0.1" step="0.1" value={draft.effort} onChange={event => updateScoreDraft(theme, 'effort', event.target.value)} placeholder="Required" /><input aria-label={`${name} effort source`} value={draft.effortSource} onChange={event => updateScoreDraft(theme, 'effortSource', event.target.value)} placeholder="Effort source or estimate basis" /></label>
          </div>
          <label className="scoring-source-field">Assumptions<textarea value={draft.assumptions} onChange={event => updateScoreDraft(theme, 'assumptions', event.target.value)} rows={2} placeholder="What should reviewers validate before committing?" /></label>
        </article>
      })}</div>
    </section>}
    {empty && !visibleScores.length ? <EmptyState title="Nothing to prioritize yet" detail="Import feedback before scoring product opportunities." action="Import feedback" onClick={onImport} /> : visibleScores.length ? <>
      <div className="score-explainer"><label>Scoring framework<select value={framework} onChange={event => { setFramework(event.target.value as 'rice' | 'weighted'); setScores([]); setScoresScopeKey(scoreScopeKey) }}><option value="rice">RICE: reach × impact × confidence ÷ effort</option><option value="weighted">Customer impact weighted: reach 35% · impact 40% · confidence 25%</option></select></label><p>Scores are calculated from the inputs above. Source notes are user-provided; treat every result as provisional until validated.</p></div>
      <div className="table-card priority-table"><div className="table-summary"><strong>{visibleScores.length} opportunities</strong><span>Sorted by deterministic {framework === 'rice' ? 'RICE' : 'weighted'} score</span></div><div className="table-scroll"><table><thead><tr><th>Opportunity</th><th>Reach</th><th>Impact</th><th>Confidence</th><th>Effort</th><th>Score</th><th>Priority</th><th>Evidence</th></tr></thead><tbody>{visibleScores.map((item, index) => {
        const title = item.title ?? 'Untitled opportunity'
        const ids = themeEvidenceIds(themes, title, item.id)
        return <tr key={item.id ?? `${title}-${index}`}><td><button className="theme-evidence-title" type="button" disabled={!ids.length} onClick={() => setEvidenceDialog({ title: `${title} feedback`, ids })}>{title}</button><small>{item.warnings?.join(' ') || 'Evidence-backed estimate'}</small></td><td>{item.components?.reach ?? '—'}</td><td>{item.components?.impact ?? '—'}</td><td>{item.components?.confidence != null ? `${Math.round(item.components.confidence * 100)}%` : '—'}</td><td>{item.components?.effort ?? '—'}</td><td><strong className="score">{item.score?.toFixed(2) ?? '—'}</strong><small className="score-provisional">Provisional</small></td><td><span className={`priority ${item.rank === 1 ? 'high' : item.rank && item.rank <= 3 ? 'medium' : 'low'}`}>{item.rank === 1 ? 'High' : item.rank && item.rank <= 3 ? 'Medium' : 'Low'}</span></td><td><button className="theme-evidence-count" type="button" disabled={!ids.length} onClick={() => setEvidenceDialog({ title: `${title} feedback`, ids })}>{ids.length} records · View</button></td></tr>
      })}</tbody></table></div></div>
    </> : <div className="card empty-page"><div className="empty-illustration"><Gauge size={24} /></div><h2>Ready to rank your opportunities</h2><p>Choose a framework, then calculate scores from the current themes.</p><div className="inline-controls"><select value={framework} onChange={event => setFramework(event.target.value as 'rice' | 'weighted')}><option value="rice">RICE</option><option value="weighted">Weighted impact</option></select><button className="button primary" onClick={() => void score()}>Calculate scores</button></div></div>}
    {status && <p className="auth-error" role="alert">{status}</p>}
    {evidenceDialog && <FeedbackEvidenceDialog title={evidenceDialog.title} ids={evidenceDialog.ids} records={records} recordsLoading={recordsLoading} recordsError={recordsError} onClose={() => setEvidenceDialog(null)} />}
  </div>
}

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(item => typeof item === 'string')
}

function isConfidence(value: unknown): value is 'high' | 'medium' | 'low' {
  return value === 'high' || value === 'medium' || value === 'low'
}

function isAgentFinding(value: unknown): value is MultiAgentAgent['findings'][number] {
  if (!isObject(value)) return false
  const sentiments = ['positive', 'neutral', 'negative', null]
  return typeof value.title === 'string' && typeof value.detail === 'string'
    && ['observed', 'inferred', 'suggestion'].includes(String(value.kind))
    && isStringArray(value.evidence_ids) && isConfidence(value.confidence)
    && typeof value.confidence_basis === 'string'
    && (value.sentiment === undefined || sentiments.includes(value.sentiment as string | null))
    && (value.customer_need === undefined || value.customer_need === null || typeof value.customer_need === 'string')
    && (value.product_experience === undefined || value.product_experience === null || typeof value.product_experience === 'string')
    && (value.customer_impact === undefined || value.customer_impact === null || typeof value.customer_impact === 'string')
}

function isStrategyRecommendation(value: unknown): value is MultiAgentAgent['recommendations'][number] {
  if (!isObject(value)) return false
  return ['direct_request', 'evidence_opportunity', 'suggestion'].includes(String(value.category))
    && typeof value.title === 'string' && typeof value.problem === 'string'
    && isStringArray(value.evidence_ids) && typeof value.business_value === 'string'
    && typeof value.expected_impact === 'string'
    && ['high', 'medium', 'low', 'unranked'].includes(String(value.priority))
    && isStringArray(value.implementation_considerations) && isStringArray(value.risks)
    && isStringArray(value.assumptions) && isConfidence(value.confidence)
}

function isRiceOpportunity(value: unknown): value is MultiAgentResult['rice'][number] {
  if (!isObject(value)) return false
  const nullableNumber = (item: unknown) => item === null || (typeof item === 'number' && Number.isFinite(item))
  const nullableString = (item: unknown) => item === null || typeof item === 'string'
  return typeof value.id === 'string' && typeof value.title === 'string'
    && isStringArray(value.evidence_ids)
    && nullableNumber(value.reach) && nullableString(value.reach_source)
    && nullableNumber(value.impact) && nullableString(value.impact_source)
    && nullableNumber(value.confidence) && nullableString(value.confidence_source)
    && nullableNumber(value.effort) && nullableString(value.effort_unit) && nullableString(value.effort_source)
    && nullableNumber(value.score)
    && ['calculated', 'insufficient_data'].includes(String(value.score_status))
    && (value.rank === null || typeof value.rank === 'number')
    && isStringArray(value.assumptions) && isStringArray(value.missing_information)
}

function isAgentEvidence(value: unknown): value is MultiAgentAgent['evidence'][number] {
  if (!isObject(value)) return false
  return typeof value.id === 'string' && (value.feedback_id === undefined || value.feedback_id === null || typeof value.feedback_id === 'string')
    && typeof value.excerpt === 'string' && typeof value.source === 'string'
    && (value.match_type === 'retrieved' || value.match_type === 'context')
}

function streamAgent(value: unknown): MultiAgentAgent | null {
  if (!isObject(value) || !isObject(value.output)) return null
  const statuses: MultiAgentAgent['status'][] = ['complete', 'deterministic', 'fallback', 'failed', 'insufficient_evidence', 'not_ready']
  if (typeof value.role !== 'string' || typeof value.agent_name !== 'string' || typeof value.summary !== 'string'
    || !Array.isArray(value.findings) || !value.findings.every(isAgentFinding)
    || !Array.isArray(value.evidence) || !value.evidence.every(isAgentEvidence)
    || !Array.isArray(value.recommendations) || !value.recommendations.every(isStrategyRecommendation)
    || !isStringArray(value.assumptions) || !isConfidence(value.confidence)
    || typeof value.confidence_basis !== 'string'
    || typeof value.processing_time_ms !== 'number' || !Number.isFinite(value.processing_time_ms)
    || typeof value.provider !== 'string' || typeof value.model !== 'string'
    || typeof value.fallback_used !== 'boolean' || !statuses.includes(value.status as MultiAgentAgent['status'])
    || (value.warning !== undefined && value.warning !== null && typeof value.warning !== 'string')) return null
  return value as unknown as MultiAgentAgent
}

function isSynthesis(value: unknown): value is MultiAgentResult['synthesis'] {
  if (!isObject(value)) return false
  return typeof value.overview === 'string' && typeof value.overall_customer_sentiment === 'string'
    && Array.isArray(value.key_findings) && value.key_findings.every(isAgentFinding)
    && Array.isArray(value.product_opportunities) && value.product_opportunities.every(isStrategyRecommendation)
    && Array.isArray(value.evidence_backed_recommendations) && value.evidence_backed_recommendations.every(isStrategyRecommendation)
    && Array.isArray(value.opportunity_prioritization) && value.opportunity_prioritization.every(isRiceOpportunity)
    && typeof value.delivery_direction === 'string'
    && isStringArray(value.business_impact) && isStringArray(value.risks_and_missing_information)
    && isStringArray(value.next_actions) && isStringArray(value.verified_facts)
    && isStringArray(value.assumptions_and_suggestions)
}

function streamResult(value: unknown): MultiAgentResult | null {
  if (!isObject(value)) return null
  const provenance = value.provenance
  const sentiment = value.sentiment
  const lifecycleStatuses: AnalysisLifecycle[] = ['QUEUED', 'PROCESSING', 'AGENTS_COMPLETED', 'SYNTHESIZING', 'COMPLETED', 'PARTIAL_COMPLETION', 'FAILED']
  if (typeof value.answer !== 'string' || !Array.isArray(value.agents) || !value.agents.every(agent => streamAgent(agent) !== null)
    || !Array.isArray(value.citations) || !value.citations.every(citation => isObject(citation)
      && typeof citation.id === 'string' && typeof citation.excerpt === 'string'
      && typeof citation.source === 'string' && typeof citation.score === 'number'
      && (citation.match_type === 'retrieved' || citation.match_type === 'context'))
    || !Array.isArray(value.rice) || !value.rice.every(isRiceOpportunity)
    || !isStringArray(value.recommendations)
    || !isSynthesis(value.synthesis)
    || !lifecycleStatuses.includes(value.lifecycle_status as AnalysisLifecycle)
    || !isObject(provenance) || typeof provenance.provider !== 'string' || typeof provenance.model !== 'string'
    || !isObject(sentiment)
    || (value.workspace_analytics !== null && value.workspace_analytics !== undefined && !isObject(value.workspace_analytics))) return null
  return {
    answer: value.answer,
    synthesis: value.synthesis,
    lifecycle_status: value.lifecycle_status as MultiAgentResult['lifecycle_status'],
    persisted_at: typeof value.persisted_at === 'string' ? value.persisted_at : null,
    agents: value.agents.map(streamAgent) as MultiAgentAgent[],
    citations: value.citations as MultiAgentResult['citations'],
    rice: value.rice,
    jira: isObject(value.jira) ? value.jira : null,
    sentiment: sentiment as MultiAgentResult['sentiment'],
    workspace_analytics: isObject(value.workspace_analytics)
      ? value.workspace_analytics as MultiAgentResult['workspace_analytics'] : null,
    recommendations: value.recommendations,
    provenance: {
      provider: provenance.provider,
      model: provenance.model,
      fallback_used: provenance.fallback_used === true,
    },
    analysis_id: typeof value.analysis_id === 'string' ? value.analysis_id : null,
  }
}

function EvidenceLinks({ ids, onOpenEvidence }: { ids: string[]; onOpenEvidence: (feedbackId: string) => void }) {
  const uniqueIds = [...new Set(ids)]
  if (!uniqueIds.length) return null
  return <div className="copilot-evidence-links"><span>Evidence</span>{uniqueIds.map((id, index) =>
    <button key={id} type="button" title={id} onClick={() => onOpenEvidence(id)} aria-label={`Open feedback record ${id}`}>#{index + 1}</button>)}</div>
}

function CopilotPage({ workspaceId, workspaceName, overview, records, feedbackState, feedbackError, onOpenEvidence, onImport, onNavigate, filterControl, workspaceFilters, locale }: {
  workspaceId: string
  workspaceName: string
  overview: Record<string, unknown> | null
  records: FeedbackRecord[]
  locale: Locale
  feedbackState: 'loading' | 'error' | 'empty' | 'ready'
  feedbackError: string
  onOpenEvidence: (feedbackId: string) => void
  onImport: () => void
  onNavigate: (page: PageKey) => void
  filterControl: React.ReactNode
  workspaceFilters: WorkspaceFilters
}) {
  const [question, setQuestion] = useState('')
  const [answeredQuestion, setAnsweredQuestion] = useState('')
  const [result, setResult] = useState<MultiAgentResult | null>(null)
  const [streamedAgents, setStreamedAgents] = useState<MultiAgentAgent[]>([])
  const [agentStatuses, setAgentStatuses] = useState<Record<string, string>>({})
  const [lifecycleStatus, setLifecycleStatus] = useState<AnalysisLifecycle | null>(null)
  const [error, setError] = useState('')
  const [riceInputError, setRiceInputError] = useState('')
  const [riceDrafts, setRiceDrafts] = useState<Record<string, RICEInputDraft>>({})
  const [busy, setBusy] = useState(false)
  const [history, setHistory] = useState<SavedAgentRun[]>([])
  const [selectedHistoryId, setSelectedHistoryId] = useState<string | null>(null)
  const [historyError, setHistoryError] = useState('')
  const [historyLoading, setHistoryLoading] = useState(true)
  const [backgroundJob, setBackgroundJob] = useState<AnalysisJob | null>(null)
  const [backgroundJobError, setBackgroundJobError] = useState('')
  const [workspaceRun, setWorkspaceRun] = useState<SavedAgentRun | null>(null)
  const [workspaceAgents, setWorkspaceAgents] = useState<MultiAgentAgent[]>([])
  const [workspaceAgentTrigger, setWorkspaceAgentTrigger] = useState('')
  const [workspaceAgentLoading, setWorkspaceAgentLoading] = useState(true)
  const [workspaceAgentError, setWorkspaceAgentError] = useState('')
  const [evidenceSearch, setEvidenceSearch] = useState('')
  const [evidenceSentiment, setEvidenceSentiment] = useState('all')
  const [evidenceSource, setEvidenceSource] = useState('all')
  const [analysisNotice, setAnalysisNotice] = useState('')
  const streamController = useRef<AbortController | null>(null)
  const analysisNoticeTimeout = useRef<number | null>(null)
  const questionInput = useRef<HTMLTextAreaElement>(null)
  const dismissAnalysisNotice = () => {
    if (analysisNoticeTimeout.current !== null) {
      window.clearTimeout(analysisNoticeTimeout.current)
      analysisNoticeTimeout.current = null
    }
    setAnalysisNotice('')
  }
  const showAnalysisNotice = (message: string) => {
    if (analysisNoticeTimeout.current !== null) window.clearTimeout(analysisNoticeTimeout.current)
    setAnalysisNotice(message)
    analysisNoticeTimeout.current = window.setTimeout(() => {
      setAnalysisNotice('')
      analysisNoticeTimeout.current = null
    }, 5000)
  }
  const refreshHistory = useCallback(async () => {
    try {
      const runs = await api.agentRuns(workspaceId)
      setHistory(runs.filter(run => JSON.stringify(run.filters ?? {}) === JSON.stringify(workspaceFilters)))
      setHistoryError('')
    } catch (requestError) {
      setHistoryError(requestError instanceof Error ? requestError.message : 'Unable to load Copilot history.')
    }
  }, [workspaceId, workspaceFilters])
  const refreshWorkspaceAgentRun = useCallback(async () => {
    const runs = await api.workspaceAgentRuns(workspaceId, 20)
    const latest = runs.find(run => JSON.stringify(run.filters ?? {}) === JSON.stringify(workspaceFilters)) ?? null
    if (!latest) {
      setWorkspaceRun(null)
      setWorkspaceAgents([])
      setWorkspaceAgentTrigger('')
      setWorkspaceAgentError('')
      return
    }
    const savedResult = streamResult(latest.result)
    if (!savedResult) throw new Error('The saved workspace agent analysis has an unsupported response format.')
    setWorkspaceRun(latest)
    setWorkspaceAgents(savedResult.agents)
    setWorkspaceAgentTrigger(latest.trigger_question ?? '')
    setWorkspaceAgentError('')
  }, [workspaceId, workspaceFilters])
  useEffect(() => {
    streamController.current?.abort()
    let active = true
    api.agentRuns(workspaceId).then(runs => {
      if (active) setHistory(runs.filter(run => JSON.stringify(run.filters ?? {}) === JSON.stringify(workspaceFilters)))
    }).catch(requestError => {
      if (active) setHistoryError(requestError instanceof Error ? requestError.message : 'Unable to load Copilot history.')
    }).finally(() => {
      if (active) setHistoryLoading(false)
    })
    api.workspaceAgentRuns(workspaceId, 20).then(runs => {
      if (!active) return
      const latest = runs.find(run => JSON.stringify(run.filters ?? {}) === JSON.stringify(workspaceFilters)) ?? null
      if (!latest) {
        setWorkspaceRun(null)
        setWorkspaceAgents([])
        setWorkspaceAgentTrigger('')
        setWorkspaceAgentError('')
        return
      }
      const savedResult = streamResult(latest.result)
      if (!savedResult) {
        setWorkspaceAgentError('The saved workspace agent analysis has an unsupported response format.')
        return
      }
      setWorkspaceRun(latest)
      setWorkspaceAgents(savedResult.agents)
      setWorkspaceAgentTrigger(latest.trigger_question ?? '')
      setWorkspaceAgentError('')
    }).catch(requestError => {
      if (active) setWorkspaceAgentError(requestError instanceof Error ? requestError.message : 'Unable to load workspace agent analysis.')
    }).finally(() => {
      if (active) setWorkspaceAgentLoading(false)
    })
    return () => {
      active = false
      streamController.current?.abort()
      if (analysisNoticeTimeout.current !== null) {
        window.clearTimeout(analysisNoticeTimeout.current)
        analysisNoticeTimeout.current = null
      }
    }
  }, [workspaceId, refreshWorkspaceAgentRun, refreshHistory, workspaceFilters])
  useEffect(() => {
    let active = true
    let timer: number | null = null
    const pollJobs = async () => {
      try {
        const [questionJobs, workspaceJobs] = await Promise.all([
          api.analysisJobs(workspaceId, 'question', 10),
          api.analysisJobs(workspaceId, 'workspace', 10),
        ])
        if (!active) return
        const jobs = [...questionJobs, ...workspaceJobs]
        const createdAt = (job: AnalysisJob) => Date.parse(job.created_at ?? '') || 0
        const running = jobs.filter(job => job.status === 'queued' || job.status === 'processing')
          .sort((left, right) => createdAt(right) - createdAt(left))
        const latest = running[0] ?? jobs.sort((left, right) => createdAt(right) - createdAt(left))[0] ?? null
        setBackgroundJob(latest)
        setBackgroundJobError('')
        if (latest?.status === 'queued' || latest?.status === 'processing') {
          timer = window.setTimeout(() => void pollJobs(), 1500)
        } else if (latest?.status === 'completed') {
          if (latest.scope === 'workspace') {
            refreshWorkspaceAgentRun().catch(requestError => {
              if (active) setWorkspaceAgentError(requestError instanceof Error ? requestError.message : 'Unable to load workspace agent analysis.')
            })
          } else {
            void refreshHistory()
          }
        }
      } catch (requestError) {
        if (active) setBackgroundJobError(requestError instanceof Error ? requestError.message : 'Unable to check background analysis status.')
      }
    }
    void pollJobs()
    return () => {
      active = false
      if (timer !== null) window.clearTimeout(timer)
    }
  }, [workspaceId, backgroundJob?.id, backgroundJob?.status, refreshHistory, refreshWorkspaceAgentRun])
  useEffect(() => {
    const handleWorkspaceAgentRunsUpdated = (event: Event) => {
      const detail = (event as CustomEvent<{ workspaceId?: string }>).detail
      if (detail?.workspaceId !== workspaceId) return
      refreshWorkspaceAgentRun().catch(requestError => {
        setWorkspaceAgentError(requestError instanceof Error ? requestError.message : 'Unable to load workspace agent analysis.')
      })
    }
    window.addEventListener('nexora:workspace-agent-runs-updated', handleWorkspaceAgentRunsUpdated)
    return () => window.removeEventListener('nexora:workspace-agent-runs-updated', handleWorkspaceAgentRunsUpdated)
  }, [workspaceId, refreshWorkspaceAgentRun])
  const markRunningAgentsFailed = () => {
    setAgentStatuses(current => {
      const next = { ...current }
      for (const [role, status] of Object.entries(next)) {
        if (status === 'running') next[role] = 'failed'
      }
      return next
    })
  }
  const ask = async (riceInputs?: RICEScoringInput[]) => {
    const submittedQuestion = question.trim() || answeredQuestion
    if (!submittedQuestion || feedbackState !== 'ready') return
    const controller = new AbortController()
    streamController.current?.abort()
    streamController.current = controller
    try {
      setBusy(true)
      dismissAnalysisNotice()
      setError('')
      setRiceInputError('')
      setResult(null)
      setSelectedHistoryId(null)
      setStreamedAgents([])
      setAgentStatuses({})
      setLifecycleStatus('PROCESSING')
      setAnsweredQuestion(submittedQuestion)
      setWorkspaceAgentError('')
      let receivedCompletion = false
      let terminalLifecycle: AnalysisLifecycle | null = null
      await api.streamMultiAgent(workspaceId, {
        question: submittedQuestion,
        use_llm: true,
        response_language: locale,
        filters: workspaceFilters,
        ...(riceInputs?.length ? { rice_inputs: riceInputs } : {}),
      }, (event, data) => {
        if (controller.signal.aborted) return
        if (!data || typeof data !== 'object') return
        const eventData = data as Record<string, unknown>
        if (event === 'job' && typeof eventData.job_id === 'string') {
          setBackgroundJob({
            id: eventData.job_id,
            scope: 'question',
            status: eventData.status === 'processing' ? 'processing' : 'queued',
            question: submittedQuestion,
          })
        } else if (event === 'agent_status' && typeof eventData.role === 'string') {
          setAgentStatuses(current => ({ ...current, [eventData.role as string]: 'running' }))
        } else if (event === 'agent_result' && typeof eventData.role === 'string') {
          const agent = streamAgent(eventData)
          if (!agent) {
            setAgentStatuses(current => ({ ...current, [eventData.role as string]: 'failed' }))
            setError(`The ${eventData.role} agent returned a response that could not be displayed. Please retry.`)
            return
          }
          setStreamedAgents(current => [...current.filter(item => item.role !== agent.role), agent])
          setAgentStatuses(current => ({ ...current, [agent.role]: agent.status }))
        } else if (event === 'completed') {
          setBackgroundJob(current => current ? { ...current, status: 'completed' } : current)
          const completedResult = streamResult(eventData)
          if (completedResult) {
            receivedCompletion = true
            const finalStatus = terminalLifecycle === 'COMPLETED' || terminalLifecycle === 'PARTIAL_COMPLETION' || terminalLifecycle === 'FAILED'
              ? terminalLifecycle : completedResult.lifecycle_status
            const finalResult = { ...completedResult, lifecycle_status: finalStatus }
            setResult(finalResult)
            setLifecycleStatus(finalStatus)
          } else {
            setError('The AI service returned an invalid completed response.')
          }
        } else if (event === 'error') {
          setBackgroundJob(current => current ? { ...current, status: 'failed', error: typeof eventData.detail === 'string' ? eventData.detail : 'Copilot analysis failed.' } : current)
          setError(typeof eventData.detail === 'string' ? eventData.detail : 'Copilot analysis failed.')
          markRunningAgentsFailed()
        } else if (event === 'synthesis_status') {
          setLifecycleStatus('SYNTHESIZING')
        } else if (event === 'lifecycle' && typeof eventData.status === 'string') {
          const nextStatus = eventData.status as AnalysisLifecycle
          terminalLifecycle = nextStatus
          setLifecycleStatus(nextStatus)
        }
      }, controller.signal)
      if (!controller.signal.aborted && receivedCompletion) {
        void refreshHistory()
        showAnalysisNotice('Copilot analysis complete')
      }
      if (!controller.signal.aborted && !receivedCompletion) {
        setError(current => current || 'The AI service closed the stream without a completed response.')
        markRunningAgentsFailed()
      }
    } catch (requestError) {
      if (!controller.signal.aborted) {
        setError(requestError instanceof Error ? requestError.message : 'Unable to reach Copilot.')
        markRunningAgentsFailed()
        setResult(null)
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }
  const startNewAnalysis = () => {
    streamController.current?.abort()
    streamController.current = null
    dismissAnalysisNotice()
    setBusy(false)
    void refreshWorkspaceAgentRun().catch(requestError => {
      setWorkspaceAgentError(requestError instanceof Error ? requestError.message : 'Unable to load workspace agent analysis.')
    })
    setQuestion('')
    setAnsweredQuestion('')
    setResult(null)
    setSelectedHistoryId(null)
    setStreamedAgents([])
    setAgentStatuses({})
    setLifecycleStatus(null)
    setError('')
    setRiceInputError('')
    setEvidenceSearch('')
    setEvidenceSentiment('all')
    setEvidenceSource('all')
    setRiceDrafts({})
    requestAnimationFrame(() => questionInput.current?.focus())
  }
  const openSavedRun = (run: SavedAgentRun) => {
    const savedResult = streamResult(run.result)
    if (!savedResult) {
      setHistoryError('This saved Copilot analysis has an unsupported response format.')
      return
    }
    streamController.current?.abort()
    streamController.current = null
    setBusy(false)
    void refreshWorkspaceAgentRun().catch(requestError => {
      setWorkspaceAgentError(requestError instanceof Error ? requestError.message : 'Unable to load workspace agent analysis.')
    })
    dismissAnalysisNotice()
    const savedStatuses: AnalysisLifecycle[] = ['COMPLETED', 'PARTIAL_COMPLETION', 'FAILED']
    const savedLifecycle = savedStatuses.includes(run.status as AnalysisLifecycle)
      ? run.status as AnalysisLifecycle : savedResult.lifecycle_status
    const restoredResult = { ...savedResult, lifecycle_status: savedLifecycle }
    setQuestion(run.question)
    setAnsweredQuestion(run.question)
    setResult(restoredResult)
    setSelectedHistoryId(run.id)
    setStreamedAgents(restoredResult.agents)
    setAgentStatuses({})
    setLifecycleStatus(savedLifecycle)
    setError('')
    setEvidenceSearch('')
    setEvidenceSentiment('all')
    setEvidenceSource('all')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }
  const updateRiceDraft = (id: string, key: keyof RICEInputDraft, value: string) => {
    const emptyDraft: RICEInputDraft = {
      reach: '', reach_source: '', impact: '', impact_source: '', confidence: '',
      confidence_source: '', effort: '', effort_unit: '', effort_source: '',
    }
    setRiceDrafts(current => ({
      ...current,
      [id]: { ...emptyDraft, ...current[id], [key]: value },
    }))
  }
  const scoreWithSourcedInputs = async () => {
    const opportunities = result?.rice ?? []
    const inputs: RICEScoringInput[] = []
    for (const opportunity of opportunities) {
      const draft = riceDrafts[opportunity.id]
      if (!draft) continue
      const values = Object.values(draft)
      if (!values.some(value => value.trim())) continue
      const reach = Number(draft.reach)
      const impact = Number(draft.impact)
      const confidence = Number(draft.confidence)
      const effort = Number(draft.effort)
      if (!draft.reach.trim() || !draft.impact.trim() || !draft.confidence.trim() || !draft.effort.trim()
        || !draft.reach_source.trim() || !draft.impact_source.trim() || !draft.confidence_source.trim()
        || !draft.effort_unit.trim() || !draft.effort_source.trim()) {
        setRiceInputError(`Complete every value and source for "${opportunity.title}", or leave that opportunity blank.`)
        return
      }
      if (!Number.isFinite(reach) || reach < 0 || !Number.isFinite(impact) || impact <= 0 || impact > 3
        || !Number.isFinite(confidence) || confidence < 0 || confidence > 1 || !Number.isFinite(effort) || effort <= 0) {
        setRiceInputError(`Check numeric inputs for "${opportunity.title}": impact must be 0–3, confidence 0–1, reach non-negative, and effort above zero.`)
        return
      }
      inputs.push({
        title: opportunity.title,
        reach, reach_source: draft.reach_source.trim(),
        impact, impact_source: draft.impact_source.trim(),
        confidence, confidence_source: draft.confidence_source.trim(),
        effort, effort_unit: draft.effort_unit.trim(), effort_source: draft.effort_source.trim(),
      })
    }
    if (!inputs.length) {
      setRiceInputError('Enter sourced RICE values for at least one opportunity before recalculating.')
      return
    }
    await ask(inputs)
  }
  const workspaceSummary = overview?.summary as {
    received?: number
    analyzed?: number
    counts?: Record<string, number>
    percentages?: Record<string, number>
  } | undefined
  const workspaceCounts = workspaceSummary?.counts ?? {}
  const workspaceTotal = workspaceSummary?.received
  const analyzedTotal = workspaceSummary?.analyzed ?? 0
  const workspaceSentimentRows = [
    { key: 'positive', label: 'Positive', count: workspaceCounts.positive ?? 0, color: '#16a34a' },
    { key: 'neutral', label: 'Neutral', count: workspaceCounts.neutral ?? 0, color: '#d97706' },
    { key: 'negative', label: 'Negative', count: workspaceCounts.negative ?? 0, color: '#dc2626' },
  ].map(item => ({
    ...item,
    percentage: workspaceSummary?.percentages?.[item.key]
      ?? (analyzedTotal ? Math.round((item.count / analyzedTotal) * 100) : 0),
  }))
  const workspaceThemes = (overview?.themes as Array<{ theme_id?: string; label?: string; count?: number; negative_share?: number }> | undefined) ?? []
  const productGroups = (overview?.product_groups as Array<{
    product_group: string
    label: string
    count: number
    sentiment_counts: Record<string, number>
    themes: Array<{ label: string; count: number; negative_share: number }>
  }> | undefined) ?? []
  const workspaceThemeGroups = productGroups.length
    ? productGroups.map(group => ({
      label: group.label,
      count: group.count,
      children: group.themes.map(theme => ({
        key: `${group.product_group}-${theme.label}`,
        label: theme.label,
        count: theme.count,
        negative_share: theme.negative_share,
      })),
    }))
    : workspaceThemes.map(theme => ({
      label: theme.label ?? 'Untitled theme',
      count: theme.count ?? 0,
      children: [{
        key: theme.theme_id ?? theme.label ?? 'theme',
        label: theme.label ?? 'Untitled theme',
        count: theme.count ?? 0,
        negative_share: theme.negative_share ?? 0,
      }],
    }))
  const analysisSentimentCounts = result?.sentiment.counts ?? {}
  const analysisSentimentTotal = result?.sentiment.total ?? 0
  const analysisSentimentRows = [
    { key: 'positive', label: 'Positive', color: '#16a34a' },
    { key: 'neutral', label: 'Neutral', color: '#d97706' },
    { key: 'negative', label: 'Negative', color: '#dc2626' },
  ].map(item => {
    const count = analysisSentimentCounts[item.key] ?? 0
    return {
      ...item,
      count,
      percentage: result?.sentiment.percentages?.[item.key]
        ?? (analysisSentimentTotal ? Math.round((count / analysisSentimentTotal) * 100) : 0),
    }
  })
  const roleLabels: Record<string, string> = {
    evidence: 'Customer evidence',
    strategy: 'Product strategy',
    prioritization: 'Opportunity ranking',
    delivery: 'Delivery planning',
  }
  const roleResponsibilities: Record<string, string> = {
    evidence: 'Sentiment, customer needs, pain points, and cited evidence.',
    strategy: 'Product opportunities, business value, and risks.',
    prioritization: 'Transparent RICE scoring and opportunity comparison.',
    delivery: 'Requirements, user stories, and execution planning.',
  }
  const agentIcons: Record<string, React.ReactNode> = {
    evidence: <Search size={18} />,
    strategy: <Lightbulb size={18} />,
    prioritization: <BarChart3 size={18} />,
    delivery: <FileText size={18} />,
  }
  const agents = result?.agents ?? streamedAgents
  const agentByRole = new Map(agents.map(agent => [agent.role, agent]))
  const agentRoles = ['evidence', 'strategy', 'prioritization', 'delivery'] as const
  const lifecycleLabels: Record<AnalysisLifecycle, string> = {
    QUEUED: 'Queued', PROCESSING: 'Processing', AGENTS_COMPLETED: 'Agents completed',
    SYNTHESIZING: 'Synthesizing', COMPLETED: 'Completed', PARTIAL_COMPLETION: 'Partial completion', FAILED: 'Failed',
  }
  const lifecycleLabel = lifecycleStatus ? lifecycleLabels[lifecycleStatus] : 'Waiting'
  const synthesis = result?.synthesis
  const keyFindings = synthesis?.key_findings.filter((finding, index, findings) =>
    findings.findIndex(candidate =>
      candidate.title.trim().toLowerCase() === finding.title.trim().toLowerCase()
      && candidate.detail.trim().toLowerCase() === finding.detail.trim().toLowerCase(),
    ) === index,
  ) ?? []
  const workspacePredictions = useMemo(() => (overview?.records as Array<{ id?: string; feedback_id?: string; label?: string }> | undefined) ?? [], [overview])
  const sourceRecords = useMemo(() => [...new Map((result?.citations ?? []).map(citation => [citation.id, citation])).values()], [result])
  const availableSources = [...new Set(sourceRecords.map(citation => citation.source).filter(Boolean))]
  const evidenceItems = useMemo(() => sourceRecords.map(citation => {
    const record = records.find(item => item.id === citation.id || item.feedback_id === citation.id) ?? null
    const prediction = workspacePredictions.find(item =>
      item.id === record?.id || item.feedback_id === record?.feedback_id
      || item.id === citation.id || item.feedback_id === citation.id,
    )
    return {
      citation,
      record,
      sentiment: prediction?.label ?? record?.sentiment ?? 'Unknown',
    }
  }).filter(item => {
    const query = evidenceSearch.trim().toLowerCase()
    return (!query || `${item.citation.excerpt} ${item.citation.source} ${item.citation.id}`.toLowerCase().includes(query))
      && (evidenceSentiment === 'all' || item.sentiment.toLowerCase() === evidenceSentiment)
      && (evidenceSource === 'all' || item.citation.source === evidenceSource)
  }).sort((first, second) => second.citation.score - first.citation.score), [
    sourceRecords, records, workspacePredictions, evidenceSearch, evidenceSentiment, evidenceSource,
  ])

  const renderFindings = (agent: MultiAgentAgent) => agent.findings.length
    ? <div className="copilot-structured-list">{agent.findings.map((finding, index) => <article className="copilot-structured-item" key={`${finding.title}-${index}`}>
      <div className="copilot-item-heading"><h4>{finding.title}</h4><span className={`copilot-tag ${finding.sentiment ?? finding.kind}`}>{finding.sentiment ?? finding.kind}</span></div>
      <p>{finding.detail}</p>
      {finding.customer_need && <p><strong>Customer need:</strong> {finding.customer_need}</p>}
      {finding.product_experience && <p><strong>Product experience:</strong> {finding.product_experience}</p>}
      {finding.customer_impact && <p><strong>Impact:</strong> {finding.customer_impact}</p>}
      <small>{finding.confidence} confidence · {finding.confidence_basis}</small>
      <EvidenceLinks ids={finding.evidence_ids} onOpenEvidence={onOpenEvidence} />
    </article>)}</div>
    : <p className="copilot-no-evidence">No validated customer findings were returned.</p>

  const renderRecommendations = (agent: MultiAgentAgent) => agent.recommendations.length
    ? <div className="copilot-structured-list">{agent.recommendations.map((recommendation, index) => <article className="copilot-structured-item" key={`${recommendation.title}-${index}`}>
      <div className="copilot-item-heading"><h4>{recommendation.title}</h4><span className={`copilot-tag ${recommendation.category}`}>{recommendation.category.replace(/_/g, ' ')}</span></div>
      <p><strong>Problem:</strong> {recommendation.problem}</p>
      <p><strong>Business value:</strong> {recommendation.business_value}</p>
      <p><strong>Expected impact:</strong> {recommendation.expected_impact}</p>
      <p><strong>Priority:</strong> {recommendation.priority} · {recommendation.confidence} confidence</p>
      {recommendation.implementation_considerations.length > 0 && <p><strong>Implementation:</strong> {recommendation.implementation_considerations.join(' · ')}</p>}
      {recommendation.risks.length > 0 && <p><strong>Risks:</strong> {recommendation.risks.join(' · ')}</p>}
      {recommendation.assumptions.length > 0 && <p><strong>Assumptions:</strong> {recommendation.assumptions.join(' · ')}</p>}
      <EvidenceLinks ids={recommendation.evidence_ids} onOpenEvidence={onOpenEvidence} />
    </article>)}</div>
    : <p className="copilot-no-evidence">No product recommendations were returned.</p>

  const renderRICE = (opportunities: MultiAgentResult['rice']) => opportunities.length
    ? <div className="copilot-rice-content"><div className="copilot-rice-table-wrap"><table className="copilot-rice-table"><thead><tr><th scope="col">Opportunity</th><th scope="col">Reach</th><th scope="col">Impact</th><th scope="col">Confidence</th><th scope="col">Effort</th><th scope="col">RICE</th></tr></thead><tbody>{opportunities.map(opportunity => {
      const draft = riceDrafts[opportunity.id] ?? {
        reach: '', reach_source: '', impact: '', impact_source: '', confidence: '',
        confidence_source: '', effort: '', effort_unit: '', effort_source: '',
      }
      const fields: Array<{ key: keyof RICEInputDraft; label: string; type?: string; min?: string; max?: string; step?: string; placeholder: string }> = [
        { key: 'reach', label: 'Reach estimate', type: 'number', min: '0', step: 'any', placeholder: 'e.g. 1200' },
        { key: 'reach_source', label: 'Reach source', placeholder: 'Report, period, and population' },
        { key: 'impact', label: 'Impact (0–3)', type: 'number', min: '0.01', max: '3', step: 'any', placeholder: 'Evidence-based score' },
        { key: 'impact_source', label: 'Impact source', placeholder: 'Scale and evidence' },
        { key: 'confidence', label: 'Confidence (0–1)', type: 'number', min: '0', max: '1', step: 'any', placeholder: 'Evidence-backed confidence' },
        { key: 'confidence_source', label: 'Confidence source', placeholder: 'Study, validation, or data source' },
        { key: 'effort', label: 'Effort estimate', type: 'number', min: '0.01', step: 'any', placeholder: 'Estimate' },
        { key: 'effort_unit', label: 'Effort unit', placeholder: 'e.g. person-weeks' },
        { key: 'effort_source', label: 'Effort source', placeholder: 'Engineering estimate and date' },
      ]
      return <tr key={opportunity.id}>
        <th scope="row" data-label="Opportunity"><div className="copilot-rice-title">{opportunity.rank ? <span>#{opportunity.rank}</span> : null}<strong>{opportunity.title}</strong></div>
          {opportunity.assumptions.length > 0 && <small>Assumptions: {opportunity.assumptions.join(' · ')}</small>}
          {opportunity.missing_information.length > 0 && <small className="copilot-rice-missing">Missing: {opportunity.missing_information.join(' · ')}</small>}
          <EvidenceLinks ids={opportunity.evidence_ids} onOpenEvidence={onOpenEvidence} />
          <details className="rice-input-details"><summary>Enter sourced inputs</summary><p>RICE is not calculated until every value has a source. Customer-support actions should not wait on roadmap scoring.</p><div className="rice-input-grid">{fields.map(field => <label key={field.key}>{field.label}<input type={field.type ?? 'text'} min={field.min} max={field.max} step={field.step} value={draft[field.key]} placeholder={field.placeholder} onChange={event => updateRiceDraft(opportunity.id, field.key, event.target.value)} /></label>)}</div></details>
        </th>
        <td data-label="Reach"><strong>{opportunity.reach ?? 'Not provided'}</strong><small>{opportunity.reach_source ?? ''}</small></td>
        <td data-label="Impact"><strong>{opportunity.impact ?? 'Not provided'}</strong><small>{opportunity.impact_source ?? ''}</small></td>
        <td data-label="Confidence"><strong>{opportunity.confidence ?? 'Not provided'}</strong><small>{opportunity.confidence_source ?? ''}</small></td>
        <td data-label="Effort"><strong>{opportunity.effort ?? 'Not provided'} {opportunity.effort_unit ?? ''}</strong><small>{opportunity.effort_source ?? ''}</small></td>
        <td data-label="RICE"><span className={`copilot-rice-score ${opportunity.score_status}`}>{opportunity.score_status === 'calculated' && opportunity.score !== null ? opportunity.score.toFixed(2) : 'Insufficient data'}</span></td>
      </tr>
    })}</tbody></table></div>{riceInputError && <p className="auth-error" role="alert">{riceInputError}</p>}<button type="button" className="button secondary" onClick={() => void scoreWithSourcedInputs()} disabled={busy}>{busy ? 'Recalculating…' : 'Recalculate with sourced RICE inputs'}</button></div>
    : <p className="copilot-no-evidence">No distinct opportunity could be prioritized from the available evidence.</p>

  const renderDelivery = (agent: MultiAgentAgent) => {
    const plan = agent.output.delivery_plan as Record<string, unknown> | null | undefined
    if (!plan) return <p className="copilot-no-evidence">{String(agent.output.not_ready_reason ?? 'A delivery plan is not sufficiently validated yet.')}</p>
    const fields: Array<[string, string]> = [
      ['Problem statement', 'problem_statement'], ['Proposed solution', 'proposed_solution'],
      ['Product requirements', 'product_requirements'], ['User stories', 'user_stories'],
      ['Functional requirements', 'functional_requirements'], ['Acceptance criteria', 'acceptance_criteria'],
      ['Technical considerations', 'technical_considerations'], ['Dependencies', 'dependencies'],
      ['Risks', 'risks'], ['Success metrics', 'success_metrics'], ['Implementation phases', 'implementation_phases'],
    ]
    return <div className="delivery-plan"><h4>{String(plan.title ?? 'Implementation brief')}</h4>{fields.filter(([, key]) => ['problem_statement', 'proposed_solution', 'product_requirements'].includes(key)).map(([label, key]) => {
      const value = plan[key]
      if (typeof value === 'string') return <p key={key}><strong>{label}:</strong> {value}</p>
      if (Array.isArray(value) && value.length) return <div key={key}><strong>{label}</strong><ul>{value.map((item, index) => <li key={`${key}-${index}`}>{String(item)}</li>)}</ul></div>
      return null
    })}<EvidenceLinks ids={Array.isArray(plan.evidence_ids) ? plan.evidence_ids.filter((id): id is string => typeof id === 'string') : []} onOpenEvidence={onOpenEvidence} /><details className="delivery-plan-details"><summary>View requirements and implementation details</summary>{fields.filter(([, key]) => !['problem_statement', 'proposed_solution', 'product_requirements'].includes(key)).map(([label, key]) => {
      const value = plan[key]
      if (typeof value === 'string') return <p key={key}><strong>{label}:</strong> {value}</p>
      if (Array.isArray(value) && value.length) return <div key={key}><strong>{label}</strong><ul>{value.map((item, index) => <li key={`${key}-${index}`}>{String(item)}</li>)}</ul></div>
      return null
    })}</details></div>
  }

  const renderAgentCards = (
    teamAgents: MultiAgentAgent[],
    statuses: Record<string, string>,
    teamBusy: boolean,
    hasResult: boolean,
    scope: 'question' | 'workspace',
  ) => {
    const teamAgentByRole = new Map(teamAgents.map(agent => [agent.role, agent]))
    return <div className="copilot-agent-grid">{agentRoles.map(role => {
      const agent = teamAgentByRole.get(role)
      const status = agent?.status ?? statuses[role] ?? (teamBusy ? 'waiting' : hasResult ? 'failed' : feedbackState === 'ready' ? 'ready' : feedbackState === 'loading' ? 'loading' : 'not_ready')
      const statusLabel = status === 'running' ? 'Processing' : status === 'complete' ? 'Complete'
        : status === 'failed' ? 'Failed' : status === 'insufficient_evidence' || status === 'not_ready' ? 'Needs attention'
          : status === 'fallback' || status === 'deterministic' || agent?.fallback_used ? 'Needs review'
            : status === 'loading' ? 'Loading' : status === 'ready' ? 'Ready' : 'Waiting'
      const statusTone = status === 'running' ? 'processing' : status === 'failed' ? 'failed'
        : status === 'insufficient_evidence' || status === 'not_ready' ? 'attention'
          : status === 'fallback' || status === 'deterministic' || agent?.fallback_used ? 'review'
            : status === 'waiting' || status === 'loading' ? 'waiting' : 'complete'
      return <article className={`card copilot-agent-card agent-${role}`} key={role}>
        <div className="copilot-agent-head"><span className={`copilot-agent-icon agent-${role}`}>{agentIcons[role]}</span><div><h3>{roleLabels[role]}</h3><span>{roleResponsibilities[role]}</span></div><span className={`copilot-status ${statusTone}`}><i />{statusLabel}</span></div>
        <p className="copilot-agent-summary">{agent?.summary ?? (scope === 'workspace'
          ? feedbackState === 'ready' ? 'Will analyze relevant persisted workspace feedback after each Copilot run.' : 'Import customer feedback to enable this agent.'
          : feedbackState === 'ready' ? 'Ready to analyze the persisted workspace evidence when you submit a question.' : 'Import customer feedback to enable this agent.')}</p>
        {teamBusy && !agent && <p className="copilot-agent-placeholder">Analyzing persisted workspace evidence…</p>}
        {agent && <div className="copilot-agent-meta"><span>{agent.evidence.length} evidence records</span><span>{agent.confidence} confidence</span><span>{agent.processing_time_ms < 1000 ? `${agent.processing_time_ms} ms` : `${(agent.processing_time_ms / 1000).toFixed(1)} s`}</span></div>}
        {agent && <details className="copilot-agent-details">
          <summary>View analysis details</summary>
          <div className="copilot-agent-analysis">
          {role === 'evidence' && <>{agent.output.overall_sentiment && <p><strong>Evidence sentiment:</strong> {String(agent.output.overall_sentiment)}</p>}{renderFindings(agent)}</>}
          {role === 'strategy' && renderRecommendations(agent)}
          {role === 'prioritization' && <p className="muted">{scope === 'workspace' ? 'This ranking summarizes opportunities found in the workspace sample. Review sourced RICE inputs before prioritizing.' : 'The complete RICE comparison and sourced scoring inputs are shown in Opportunity ranking below.'}</p>}
          {role === 'delivery' && <>{scope === 'workspace' ? renderDelivery(agent) : <p className="muted">{agent.output.delivery_plan ? 'The delivery brief is shown in Delivery planning below.' : String(agent.output.not_ready_reason ?? 'A delivery plan is not sufficiently validated yet.')}</p>}</>}
          {agent.evidence.length > 0 && <div className="copilot-agent-evidence"><h4>Supporting evidence</h4>{agent.evidence.map(item => <blockquote key={item.id}><p>“{item.excerpt}”</p><button className="citation-open" onClick={() => onOpenEvidence(item.id)}>{item.source} · Open feedback</button></blockquote>)}</div>}
          {agent.assumptions.length > 0 && <p className="copilot-agent-assumptions"><strong>Assumptions:</strong> {agent.assumptions.join(' · ')}</p>}
          <small className="agent-duration">{agent.confidence} confidence · {agent.confidence_basis}</small>
          </div>
        </details>}
        {agent?.warning && <p className="agent-warning" role="status">{agent.warning}</p>}
      </article>
    })}</div>
  }

  const opportunityRows = synthesis?.opportunity_prioritization.length
    ? synthesis.opportunity_prioritization : result?.rice ?? []
  const deliveryAgent = agentByRole.get('delivery')
  return <div className="page copilot-page">
    <PageHeader title={translate(locale, 'AI Copilot')} description="Turn customer feedback into product decisions with four specialized agents." action={<div className="copilot-header-actions">
      <button className="button primary" onClick={startNewAnalysis}><Plus size={16} />{translate(locale, 'New analysis')}</button>
    </div>} />
    {filterControl}
    {analysisNotice && <div className="copilot-analysis-toast" role="status" aria-live="polite" aria-atomic="true"><span><Check size={17} />{analysisNotice}</span><button type="button" onClick={dismissAnalysisNotice} aria-label="Dismiss analysis notification"><X size={16} /></button></div>}
    {backgroundJobError && <p className="auth-error" role="alert">{backgroundJobError}</p>}
    {!busy && backgroundJob && (backgroundJob.status === 'queued' || backgroundJob.status === 'processing') && <div className="copilot-background-job" role="status" aria-live="polite">
      <RefreshCw size={17} className="refreshing" />
      <span>{backgroundJob.scope === 'workspace' ? 'Workspace agents' : 'Copilot analysis'} {backgroundJob.status === 'queued' ? 'is queued' : 'is continuing in the background'}{backgroundJob.question ? `: ${backgroundJob.question}` : ''}</span>
    </div>}
    {!busy && backgroundJob?.status === 'failed' && <div className="workspace-agent-refresh-error" role="alert">
      <span>{backgroundJob.error || 'The previous analysis did not complete.'}</span>
      {backgroundJob.question && <button className="button secondary" onClick={() => { setQuestion(backgroundJob.question); questionInput.current?.focus() }}>Review question and retry</button>}
    </div>}

    <div className="copilot-page-shell">
      <section className="card copilot-composer" id="copilot-composer" aria-labelledby="copilot-composer-title">
        <div className="copilot-composer-heading"><div><span className="eyebrow">{translate(locale, 'Ask Nexora')}</span><h2 id="copilot-composer-title">What would you like to understand about your product?</h2><p>Ask about customer sentiment, recurring problems, feature opportunities, or delivery plans.</p></div><span className="copilot-composer-mark"><Sparkles size={20} /></span></div>
        <div className="copilot-context"><span className={`copilot-connection-dot ${feedbackState !== 'ready' ? 'muted' : ''}`} />{feedbackState === 'loading' ? 'Loading feedback for this workspace…' : feedbackState === 'error' ? 'Workspace feedback could not be loaded.' : feedbackState === 'empty' ? 'Import feedback before running the agents.' : `Using persisted feedback from ${workspaceName}.`}</div>
        {feedbackState === 'error' && <p className="auth-error" role="alert">{feedbackError}</p>}
        {feedbackState === 'empty' && <p className="copilot-feedback-required" role="status">Your question is not treated as customer evidence. Import a CSV or JSON file to run an evidence-grounded analysis.</p>}
        <label className="sr-only" htmlFor="copilot-question">Ask Nexora about your product</label>
        <textarea ref={questionInput} id="copilot-question" rows={4} maxLength={1000} value={question} onChange={event => setQuestion(event.target.value)} placeholder="Ask a product question or tell the agents what decision you are working on…" />
        <div className="copilot-composer-footer"><span>{question.length}/1000</span><div><button className="button secondary" onClick={onImport}><Upload size={16} />Import feedback</button><button className="button primary" onClick={() => void ask()} disabled={busy || question.trim().length < 3 || feedbackState !== 'ready'}>{busy ? <><RefreshCw size={16} className="refreshing" />Analyzing…</> : feedbackState === 'empty' ? 'Import feedback to continue' : feedbackState === 'loading' ? 'Loading feedback…' : feedbackState === 'error' ? 'Feedback unavailable' : <>Ask product agents <ArrowUpRight size={16} /></>}</button></div></div>
        {error && <p className="auth-error" role="alert">{error}</p>}
        <div className="copilot-suggestions"><span>Try asking</span>{[
          'What are our biggest customer complaints?',
          'Which features should we prioritize?',
          'What do customers appreciate most?',
          'Generate a product improvement roadmap.',
        ].map(prompt => <button key={prompt} type="button" onClick={() => { setQuestion(prompt); questionInput.current?.focus() }}>{prompt}</button>)}</div>
      </section>

      <section className="copilot-analysis-sentiment" aria-labelledby="copilot-sentiment-title">
        <div className="copilot-section-heading"><div><span className="eyebrow">Current analysis</span><h2 id="copilot-sentiment-title">Sentiment intelligence</h2><p>Sentiment across feedback cited by this analysis; workspace-wide stats are shown separately below.</p></div>{result && <span className="chart-chip">{analysisSentimentTotal} cited records</span>}</div>
        {busy && !result ? <p className="copilot-sentiment-loading" role="status"><RefreshCw size={16} className="refreshing" />Analyzing cited customer feedback…</p> : result ? <>
          {analysisSentimentTotal > 0 ? <>
            <div className="copilot-kpi-grid">
              {analysisSentimentRows.map(item => <article className={`copilot-kpi ${item.key}`} key={item.key}><span>{item.key === 'positive' ? <Zap size={17} /> : item.key === 'neutral' ? <Target size={17} /> : <Flag size={17} />}{item.label} sentiment</span><strong>{item.percentage}%</strong><small>{item.count} cited {item.count === 1 ? 'record' : 'records'}</small></article>)}
            </div>
            <div className="copilot-distribution">
              <div className="copilot-section-heading compact"><div><h3>Analysis sentiment distribution</h3><p>{analysisSentimentTotal} cited feedback {analysisSentimentTotal === 1 ? 'record' : 'records'}</p></div><span className="muted">Current analysis</span></div>
              <div className="copilot-distribution-bar" role="img" aria-label={`Current analysis sentiment: ${analysisSentimentRows.map(item => `${item.label} ${item.percentage}%`).join(', ')}`}>
                {analysisSentimentRows.map(item => <i key={item.key} className={item.key} style={{ width: `${item.percentage}%` }} />)}
              </div>
              <div className="copilot-distribution-legend">{analysisSentimentRows.map(item => <span key={item.key}><i className={item.key} />{item.label} <strong>{item.percentage}%</strong></span>)}</div>
            </div>
          </> : <p className="copilot-no-evidence">No cited feedback records were available for sentiment analysis.</p>}
        </> : <p className="copilot-no-evidence">Run an analysis to see sentiment for its cited feedback.</p>}
      </section>

      <section className="copilot-agent-section" aria-labelledby="copilot-agents-title">
        <div className="copilot-section-heading"><div><span className="eyebrow">Current analysis</span><h2 id="copilot-agents-title">Nexora AI agent team</h2><p>Four specialists analyze feedback relevant to your question.</p></div><span className="chart-chip">{busy ? `${agents.length} of 4 responded · ${lifecycleLabel}` : result ? `${agents.length} of 4 responses · ${lifecycleLabel}` : feedbackState === 'ready' ? '4 agents ready' : 'Import feedback to begin'}</span></div>
        {(busy || result) && answeredQuestion && <p className="copilot-agent-question" role={busy ? 'status' : undefined}><strong>{busy ? 'Analyzing feedback for:' : 'Responses for:'}</strong> {answeredQuestion}</p>}
        {agents.length || busy || result
          ? renderAgentCards(agents, agentStatuses, busy, Boolean(result), 'question')
          : <p className="copilot-no-evidence">Ask a question to see each agent’s findings and evidence here.</p>}
      </section>

      <details className="copilot-workspace-intelligence copilot-disclosure">
        <summary><div className="copilot-section-heading"><div><span className="eyebrow">Workspace</span><h2 id="copilot-workspace-title">Workspace intelligence</h2><p>Workspace-wide totals from persisted records, separate from the current analysis.</p></div><span className="chart-chip">{workspaceSummary ? `${workspaceTotal ?? 0} records` : 'Loading metrics'}</span></div></summary>
        <div className="copilot-kpi-grid">
          <article className="copilot-kpi total"><span><MessageSquare size={17} />Total feedback</span><strong>{workspaceSummary ? workspaceTotal ?? 0 : '—'}</strong><small>Persisted records in this workspace</small></article>
          {workspaceSentimentRows.map(item => <article className={`copilot-kpi ${item.key}`} key={item.key}><span>{item.key === 'positive' ? <Zap size={17} /> : item.key === 'neutral' ? <Target size={17} /> : <Flag size={17} />}{item.label} sentiment</span><strong>{workspaceSummary ? `${item.percentage}%` : '—'}</strong><small>{workspaceSummary ? `${item.count} records · ${analyzedTotal} classified` : 'Loading persisted predictions'}</small></article>)}
        </div>
        <div className="copilot-distribution">
          <div className="copilot-section-heading compact"><div><h3>Customer sentiment distribution</h3><p>{analyzedTotal} persisted sentiment predictions</p></div><span className="muted">Workspace-wide</span></div>
          <div className="copilot-distribution-bar" role="img" aria-label={`Workspace sentiment: ${workspaceSentimentRows.map(item => `${item.label} ${item.percentage}%`).join(', ')}`}>
            {workspaceSentimentRows.map(item => <i key={item.key} className={item.key} style={{ width: `${item.percentage}%` }} />)}
          </div>
          <div className="copilot-distribution-legend">{workspaceSentimentRows.map(item => <span key={item.key}><i className={item.key} />{item.label} <strong>{item.percentage}%</strong></span>)}</div>
        </div>
        <div className="copilot-distribution copilot-theme-summary">
          <div className="copilot-section-heading compact"><div><h3>Workspace theme groups</h3><p>Product-path rollups and their issue themes; totals are separate from agent citations.</p></div><span className="muted">Workspace-wide</span></div>
          {workspaceThemeGroups.length ? <div className="copilot-theme-list">
            {workspaceThemeGroups.map(group => <article className="copilot-theme-group" key={group.label}>
              <div className="copilot-theme-group-heading"><strong>{group.label}</strong><span>{group.count} records · {analyzedTotal ? Math.round(group.count / analyzedTotal * 100) : 0}%</span></div>
              {group.children.length > 1 || group.children[0]?.label !== group.label ? group.children.map(child => <div className="copilot-theme-child" key={child.key}>
                <span>{child.label}</span><span>{child.count} · {Math.round(child.negative_share * 100)}% negative</span>
              </div>) : null}
            </article>)}
          </div> : <p className="copilot-no-evidence">No workspace themes are available yet.</p>}
        </div>
      </details>

      <details className="copilot-agent-section copilot-workspace-agent-section copilot-disclosure">
        <summary><div className="copilot-section-heading"><div><span className="eyebrow">Workspace-wide</span><h2 id="copilot-workspace-agents-title">Workspace agent team</h2><p>Agents analyze up to 20 relevant records; this saved snapshot refreshes after feedback imports.</p></div><span className="chart-chip">{workspaceAgentLoading ? 'Loading saved results' : workspaceAgentError ? 'Needs attention' : workspaceRun ? `${workspaceAgents.length} of 4 responses · ${workspaceRun.status.replace(/_/g, ' ')}` : feedbackState === 'ready' ? 'Awaiting feedback import' : 'Import feedback to begin'}</span></div></summary>
        {workspaceAgentTrigger && workspaceRun && <p className="copilot-agent-question"><strong>Last workspace refresh:</strong> {workspaceAgentTrigger}</p>}
        {workspaceAgentError && <p className="auth-error" role="alert">{workspaceAgentError}</p>}
        {workspaceAgentLoading ? <p className="copilot-no-evidence" role="status">Loading the latest saved workspace agent analysis…</p>
          : renderAgentCards(workspaceAgents, {}, false, Boolean(workspaceRun), 'workspace')}
        {workspaceRun?.created_at && <p className="copilot-section-note">Last workspace agent run: {new Date(workspaceRun.created_at).toLocaleString()}</p>}
      </details>

      {result && synthesis ? <section className="copilot-executive-section" aria-labelledby="copilot-executive-title">
        <div className="copilot-section-heading"><div><span className="eyebrow">Understand</span><h2 id="copilot-executive-title">Executive intelligence</h2><p>A decision brief synthesized from the agent findings and cited workspace feedback.</p></div><span className={`copilot-status ${result.lifecycle_status === 'FAILED' ? 'failed' : result.lifecycle_status === 'PARTIAL_COMPLETION' || result.provenance.fallback_used ? 'review' : 'complete'}`}><i />{result.provenance.fallback_used ? 'Needs review' : lifecycleLabel}</span></div>
        <div className="copilot-executive-grid">
          <article className="card copilot-executive-main">
            <span className="eyebrow">Executive summary</span>
            <p className="copilot-question">Question: {answeredQuestion}</p>
            <h2>{synthesis.overview}</h2>
            <div className="copilot-executive-prompt"><span>Why it matters</span>{synthesis.business_impact.length ? <ul>{synthesis.business_impact.map((item, index) => <li key={`impact-${index}`}>{item}</li>)}</ul> : <p>Business impact was not quantified by the available evidence.</p>}</div>
            <div className="copilot-executive-prompt"><span>Recommended next action</span>{synthesis.next_actions.length ? <ol>{synthesis.next_actions.map((item, index) => <li key={`action-${index}`}>{item}</li>)}</ol> : <p>No validated next action was returned.</p>}</div>
            <details className="copilot-verified-details"><summary>Verified facts, assumptions, and suggestions</summary><p><strong>Verified facts</strong></p><ul>{synthesis.verified_facts.map((item, index) => <li key={`fact-${index}`}>{item}</li>)}</ul><p><strong>Assumptions and suggestions</strong></p><ul>{synthesis.assumptions_and_suggestions.map((item, index) => <li key={`assumption-${index}`}>{item}</li>)}</ul></details>
          </article>
          <aside className="copilot-executive-aside">
            <article className="card copilot-executive-stat"><span className="eyebrow">Customer signal</span><h3>{synthesis.overall_customer_sentiment}</h3><p>Based on {sourceRecords.length} cited feedback records · {keyFindings.length} consolidated findings</p></article>
            <article className="card copilot-executive-stat"><span className="eyebrow">Product direction</span><p>{synthesis.delivery_direction || 'No delivery direction was returned.'}</p><small>{synthesis.product_opportunities.length} opportunities identified</small></article>
            <article className="card copilot-executive-stat"><span className="eyebrow">Analysis provenance</span><p>{result.provenance.provider} · {result.provenance.model}</p><small>{result.analysis_id ? `Analysis ${result.analysis_id}` : 'Analysis not linked'}{result.persisted_at ? ` · Saved ${new Date(result.persisted_at).toLocaleString()}` : ''}</small></article>
          </aside>
        </div>
        <div className="copilot-findings-grid">{keyFindings.length ? keyFindings.map((finding, index) => <article className="card copilot-finding-card" key={`${finding.title}-${index}`}><div className="copilot-item-heading"><h3>{finding.title}</h3><span className={`copilot-tag ${finding.sentiment ?? finding.kind}`}>{finding.sentiment ?? finding.kind}</span></div><p>{finding.detail}</p>{finding.customer_need && <p><strong>Customer need:</strong> {finding.customer_need}</p>}<small>{finding.confidence} confidence · {finding.confidence_basis}</small><EvidenceLinks ids={finding.evidence_ids} onOpenEvidence={onOpenEvidence} /></article>) : <div className="card copilot-empty-result"><h3>No validated findings</h3><p>Review the agent details and evidence before making a decision.</p></div>}</div>
      </section> : <section className="card copilot-empty-result"><span className="eyebrow">Executive intelligence</span><h2>Your decision brief will appear here</h2><p>Ask the agents a question after importing feedback. The final brief will summarize what happened, why it matters, and what to do next.</p></section>}

      <section className="card copilot-opportunity-section" aria-labelledby="copilot-opportunity-title">
        <div className="copilot-section-heading"><div><span className="eyebrow">Decide</span><h2 id="copilot-opportunity-title">Opportunity ranking</h2><p>Compare validated product opportunities using sourced RICE inputs.</p></div>{opportunityRows.length > 0 && <span className="chart-chip">{opportunityRows.filter(item => item.score_status === 'calculated').length} scored · {opportunityRows.length} opportunities</span>}</div>
        {result ? <>{renderRICE(opportunityRows)}<p className="copilot-section-note">RICE scores remain incomplete until reach, impact, confidence, effort, and their sources are validated. Customer-support actions should not be delayed by roadmap scoring.</p></> : <p className="copilot-no-evidence">Opportunity comparisons will appear after an analysis. No scores are estimated or fabricated.</p>}
      </section>

      <section className="card copilot-delivery-section" aria-labelledby="copilot-delivery-title">
        <div className="copilot-section-heading"><div><span className="eyebrow">Execute</span><h2 id="copilot-delivery-title">Delivery planning</h2><p>Turn a sufficiently validated opportunity into an implementation brief.</p></div>{deliveryAgent && <span className="chart-chip">{deliveryAgent.status.replace(/_/g, ' ')}</span>}</div>
        {deliveryAgent ? renderDelivery(deliveryAgent) : <p className="copilot-no-evidence">A delivery plan will appear when customer evidence supports a clear product direction.</p>}
      </section>

      <section className="card copilot-evidence-section" aria-labelledby="copilot-evidence-title">
        <div className="copilot-section-heading"><div><span className="eyebrow">Verify</span><h2 id="copilot-evidence-title">Supporting evidence</h2><p>Original, persisted feedback cited by this analysis. Open any record to inspect its workspace entry.</p></div><span className="chart-chip">{sourceRecords.length} records</span></div>
        {sourceRecords.length ? <>
          <div className="copilot-evidence-filters">
            <label className="input-wrap"><Search size={16} /><span className="sr-only">Search cited feedback</span><input value={evidenceSearch} onChange={event => setEvidenceSearch(event.target.value)} placeholder="Search cited feedback" /></label>
            <label className="filter-select"><span>Sentiment</span><select value={evidenceSentiment} onChange={event => setEvidenceSentiment(event.target.value)}><option value="all">All sentiments</option><option value="positive">Positive</option><option value="neutral">Neutral</option><option value="negative">Negative</option></select></label>
            <label className="filter-select"><span>Source</span><select value={evidenceSource} onChange={event => setEvidenceSource(event.target.value)}><option value="all">All sources</option>{availableSources.map(source => <option value={source} key={source}>{source}</option>)}</select></label>
          </div>
          {evidenceItems.length ? <div className="copilot-evidence-grid">{evidenceItems.map(({ citation, record, sentiment: label }) => <article className="copilot-evidence-card" key={citation.id}>
            <div className="copilot-evidence-meta"><span className={`copilot-tag ${label.toLowerCase()}`}>{label}</span><span>{citation.source}</span><span>Relevance {Math.round(citation.score * 100)}%</span>{citation.match_type === 'context' && <span className="copilot-context-match">Related context</span>}</div>
            <blockquote>“{record?.text ?? citation.excerpt}”</blockquote>
            <div className="copilot-evidence-footer"><small>{record?.timestamp ? new Date(record.timestamp).toLocaleDateString() : citation.match_type === 'context' ? 'Retrieved as contextual evidence' : 'Date not available'} · ID {citation.id}</small>{record ? <button className="citation-open" onClick={() => onOpenEvidence(record.id)}>{citation.source} · Open feedback <ArrowUpRight size={13} /></button> : <span className="muted">Original record is not loaded</span>}</div>
          </article>)}</div> : <p className="copilot-no-evidence">No cited records match these filters. Clear the search or choose another sentiment or source.</p>}
        </> : <p className="copilot-no-evidence">{result ? 'No feedback citations were returned for this analysis.' : 'Cited records will appear here after an analysis.'}</p>}
      </section>

      <section className="card copilot-history-section" id="copilot-history" aria-labelledby="copilot-history-title">
        <div className="copilot-section-heading"><div><span className="eyebrow">Continue</span><h2 id="copilot-history-title">Reports and analysis history</h2><p>Reopen a saved Copilot analysis or continue to report exports.</p></div><button className="button secondary" onClick={() => onNavigate('Reports')}><FileText size={16} />Open reports</button></div>
        {historyError && <p className="auth-error" role="alert">{historyError}</p>}
        {historyLoading ? <p className="copilot-no-evidence" role="status">Loading saved analyses…</p> : history.length ? <div className="report-history-list">{history.map(run => <button className={`report-history-item ${selectedHistoryId === run.id ? 'active' : ''}`} key={run.id} onClick={() => openSavedRun(run)}><span className="report-history-icon"><Bot size={16} /></span><span><strong>{run.question || 'Product analysis'}</strong><small>{run.status.replace(/_/g, ' ')} · {run.created_at ? new Date(run.created_at).toLocaleString() : 'Saved analysis'}</small></span><ChevronRight size={16} /></button>)}</div> : !historyError && <p className="copilot-no-evidence">Saved Copilot analyses will appear here after a run.</p>}
        <div className="copilot-report-actions"><span>PDF and CSV exports are available with saved executive reports.</span><button className="text-button" onClick={() => onNavigate('Reports')}>Generate or export a report <ArrowUpRight size={14} /></button></div>
      </section>
    </div>
  </div>
}

type WorkspaceProductContext = {
  analysis_id?: string | null
  received?: number
  analyzed?: number
  counts?: Record<string, number>
  percentages?: Record<string, number>
  classification_policy?: string
  focus_theme?: { label?: string; count?: number; negative_share?: number; label_is_auto?: boolean } | null
}

function ProductSentimentSnapshot({ context, heading }: { context?: WorkspaceProductContext | null; heading: string }) {
  if (!context) return null
  const counts = context.counts ?? {}
  const percentages = context.percentages ?? {}
  const analyzed = context.analyzed ?? 0
  return <section className="product-sentiment-snapshot">
    <div><strong>{heading}</strong><span>{analyzed.toLocaleString()} analyzed feedback records</span></div>
    <div className="product-sentiment-values">
      {(['positive', 'neutral', 'negative'] as const).map(label => <span className={`sentiment-${label}`} key={label}>
        <strong>{percentages[label] ?? 0}%</strong>{label} · {counts[label] ?? 0}
      </span>)}
    </div>
    {context.focus_theme && <p>Suggested focus: <strong>{context.focus_theme.label}</strong> · {context.focus_theme.count ?? 0} records · {Math.round((context.focus_theme.negative_share ?? 0) * 100)}% negative{context.focus_theme.label_is_auto ? ' · automatically grouped; validate examples' : ''}</p>}
    {context.analysis_id && <small>Based on workspace analysis {context.analysis_id.slice(0, 12)}</small>}
  </section>
}

type EditablePrd = {
  title: string
  problem: string
  proposed_solution: string
  goals: string[]
  requirements: string[]
  acceptance_criteria: string[]
  success_metrics: string[]
  risks: string[]
  open_questions: string[]
}

type EditableStory = {
  id?: string
  title: string
  story: string
  user_role: string
  business_value: string
  acceptance_criteria: string[]
  evidence_ids: string[]
  priority: string
}

function markdownList(title: string, values: string[] | undefined) {
  return values?.length ? `\n## ${title}\n\n${values.map(value => `- ${value}`).join('\n')}\n` : ''
}

function PrdPage({ workspaceId, overview, empty, onImport, onOpenEvidence }: {
  workspaceId: string
  overview: Record<string, unknown> | null
  empty: boolean
  onImport: () => void
  onOpenEvidence: (feedbackId: string) => void
}) {
  const [title, setTitle] = useState('')
  const [result, setResult] = useState<Record<string, unknown> | null>(null)
  const [storyResult, setStoryResult] = useState<Record<string, unknown> | null>(null)
  const [savedPrds, setSavedPrds] = useState<WorkspaceArtifact[]>([])
  const [savedStories, setSavedStories] = useState<WorkspaceArtifact[]>([])
  const [selectedArtifact, setSelectedArtifact] = useState<WorkspaceArtifact | null>(null)
  const [artifactVersions, setArtifactVersions] = useState<WorkspaceArtifactVersion[]>([])
  const [artifactVersionError, setArtifactVersionError] = useState('')
  const [artifactBusy, setArtifactBusy] = useState(false)
  const artifactVersionRequest = useRef<string | null>(null)
  const [editingDocument, setEditingDocument] = useState(false)
  const [draftTitle, setDraftTitle] = useState('')
  const [draftPrd, setDraftPrd] = useState<EditablePrd | null>(null)
  const [draftStories, setDraftStories] = useState<EditableStory[]>([])
  const [historyError, setHistoryError] = useState('')
  const [error, setError] = useState('')
  const [jiraStatus, setJiraStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const overviewSummary = overview?.summary as WorkspaceProductContext | undefined
  const overviewThemes = (overview?.themes as Array<{ label?: string; count?: number; negative_share?: number; label_is_auto?: boolean }> | undefined) ?? []
  const suggestedTheme = [...overviewThemes].sort((left, right) =>
    (right.count ?? 0) * (right.negative_share ?? 0) - (left.count ?? 0) * (left.negative_share ?? 0)
    || (right.count ?? 0) - (left.count ?? 0),
  )[0]
  const themeTitle = suggestedTheme?.label?.trim() ?? ''
  const suggestedTitle = themeTitle.length >= 3 ? themeTitle : 'Workspace sentiment opportunity'
  const currentWorkspaceContext: WorkspaceProductContext = {
    analysis_id: (overview?.run as { run_id?: string } | undefined)?.run_id,
    received: overviewSummary?.received,
    analyzed: overviewSummary?.analyzed,
    counts: overviewSummary?.counts,
    percentages: overviewSummary?.percentages,
    classification_policy: overviewSummary?.classification_policy,
    focus_theme: suggestedTheme ? {
      label: suggestedTheme.label,
      count: suggestedTheme.count,
      negative_share: suggestedTheme.negative_share,
      label_is_auto: suggestedTheme.label_is_auto,
    } : null,
  }
  const loadHistory = useCallback(async () => {
    try {
      const [prds, stories] = await Promise.all([
        api.workspaceArtifacts(workspaceId, 'prd'),
        api.workspaceArtifacts(workspaceId, 'user-stories'),
      ])
      setSavedPrds(prds)
      setSavedStories(stories)
      setHistoryError('')
    } catch (requestError) {
      setHistoryError(requestError instanceof Error ? requestError.message : 'Unable to load saved product documents.')
    }
  }, [workspaceId])
  const loadArtifactVersions = useCallback(async (artifactId: string) => {
    artifactVersionRequest.current = artifactId
    setArtifactVersions([])
    setArtifactVersionError('')
    try {
      const versions = await api.artifactVersions(workspaceId, artifactId)
      if (artifactVersionRequest.current === artifactId) setArtifactVersions(versions)
    } catch (requestError) {
      if (artifactVersionRequest.current === artifactId) {
        setArtifactVersionError(requestError instanceof Error ? requestError.message : 'Unable to load document version history.')
      }
    }
  }, [workspaceId])
  useEffect(() => {
    if (!workspaceId) return
    const initialLoad = window.setTimeout(() => void loadHistory(), 0)
    return () => window.clearTimeout(initialLoad)
  }, [workspaceId, loadHistory])
  const create = async () => {
    const documentTitle = title.trim() || suggestedTitle
    try {
      setBusy(true)
      setError('')
      setTitle(documentTitle)
      setStoryResult(null)
      if (documentTitle.length < 3) {
        setError('Use a PRD focus of at least 3 characters.')
        return
      }
      const created = await api.createPrd(workspaceId, { title: documentTitle })
      const { artifact, ...documentContent } = created
      setResult(documentContent)
      setSelectedArtifact({ ...artifact, content: documentContent })
      setArtifactVersions([])
      setEditingDocument(false)
      await loadHistory()
      await loadArtifactVersions(artifact.id)
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to generate PRD.')
    } finally {
      setBusy(false)
    }
  }
  const prd = result?.prd as {
    problem?: string
    proposed_solution?: string
    goals?: string[]
    requirements?: string[]
    acceptance_criteria?: string[]
    success_metrics?: string[]
    risks?: string[]
    open_questions?: string[]
    evidence?: Array<{ id: string; excerpt: string; source?: string; sentiment?: string | null }>
  } | undefined
  const createStories = async () => {
    const documentTitle = title.trim() || suggestedTitle
    try {
      setBusy(true)
      setError('')
      if (documentTitle.length < 3) {
        setError('Use a user story focus of at least 3 characters.')
        return
      }
      setTitle(documentTitle)
      const created = await api.createUserStories(workspaceId, { title: documentTitle, problem: prd?.problem ?? '' })
      const { artifact, ...documentContent } = created
      setStoryResult(documentContent)
      setSelectedArtifact({ ...artifact, content: documentContent })
      setArtifactVersions([])
      setEditingDocument(false)
      await loadHistory()
      await loadArtifactVersions(artifact.id)
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to generate user stories.')
    } finally {
      setBusy(false)
    }
  }
  const stories = Array.isArray(storyResult?.stories) ? storyResult.stories as Array<{
    id?: string
    title?: string
    story?: string
    user_role?: string
    business_value?: string
    acceptance_criteria?: string[]
    evidence_ids?: string[]
    priority?: string
  }> : []
  const beginDocumentEdit = () => {
    if (!selectedArtifact) return
    setDraftTitle(selectedArtifact.title ?? title)
    if (selectedArtifact.type === 'prd') {
      const source = selectedArtifact.content.prd as Partial<EditablePrd> | undefined
      if (!source) return
      const lines = (value: unknown) => Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
      setDraftPrd({
        title: source.title ?? selectedArtifact.title ?? '',
        problem: source.problem ?? '',
        proposed_solution: source.proposed_solution ?? '',
        goals: lines(source.goals),
        requirements: lines(source.requirements),
        acceptance_criteria: lines(source.acceptance_criteria),
        success_metrics: lines(source.success_metrics),
        risks: lines(source.risks),
        open_questions: lines(source.open_questions),
      })
      setDraftStories([])
    } else {
      const sourceStories = Array.isArray(selectedArtifact.content.stories) ? selectedArtifact.content.stories : []
      const lines = (value: unknown) => Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
      setDraftPrd(null)
      setDraftStories(sourceStories.filter(isObject).map(story => ({
        id: typeof story.id === 'string' ? story.id : undefined,
        title: typeof story.title === 'string' ? story.title : '',
        story: typeof story.story === 'string' ? story.story : '',
        user_role: typeof story.user_role === 'string' ? story.user_role : '',
        business_value: typeof story.business_value === 'string' ? story.business_value : '',
        acceptance_criteria: lines(story.acceptance_criteria),
        evidence_ids: lines(story.evidence_ids),
        priority: typeof story.priority === 'string' ? story.priority : 'medium',
      })))
    }
    setEditingDocument(true)
    setError('')
  }
  const updateDraftStory = (index: number, key: keyof EditableStory, value: string | string[]) => {
    setDraftStories(current => current.map((story, storyIndex) =>
      storyIndex === index ? { ...story, [key]: value } : story,
    ))
  }
  const saveDocument = async () => {
    if (!selectedArtifact) return
    const updatedTitle = draftTitle.trim()
    if (updatedTitle.length < 3) {
      setError('Use a document title of at least 3 characters.')
      return
    }
    if (selectedArtifact.type === 'prd' && !draftPrd) return
    if (selectedArtifact.type === 'user-stories' && (!draftStories.length || draftStories.some(story => !story.title.trim() || !story.story.trim()))) {
      setError('Each user story needs a title and story text.')
      return
    }
    const content = selectedArtifact.type === 'prd'
      ? { ...selectedArtifact.content, prd: { ...draftPrd!, title: updatedTitle } }
      : { ...selectedArtifact.content, stories: draftStories }
    try {
      setArtifactBusy(true)
      setError('')
      const updated = await api.updateArtifact(workspaceId, selectedArtifact.id, {
        title: updatedTitle,
        content,
        expected_version: selectedArtifact.version ?? 1,
      })
      setSelectedArtifact(updated)
      setTitle(updated.title ?? '')
      setEditingDocument(false)
      if (updated.type === 'prd') {
        setResult(updated.content)
        setStoryResult(null)
      } else {
        setStoryResult(updated.content)
        setResult(null)
      }
      await Promise.all([loadHistory(), loadArtifactVersions(updated.id)])
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to save document changes.')
    } finally {
      setArtifactBusy(false)
    }
  }
  const restoreDocumentVersion = async (version: number) => {
    if (!selectedArtifact) return
    try {
      setArtifactBusy(true)
      setError('')
      const restored = await api.restoreArtifactVersion(
        workspaceId, selectedArtifact.id, version, selectedArtifact.version ?? 1,
      )
      setSelectedArtifact(restored)
      setTitle(restored.title ?? '')
      setEditingDocument(false)
      if (restored.type === 'prd') {
        setResult(restored.content)
        setStoryResult(null)
      } else {
        setStoryResult(restored.content)
        setResult(null)
      }
      await Promise.all([loadHistory(), loadArtifactVersions(restored.id)])
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to restore that document version.')
    } finally {
      setArtifactBusy(false)
    }
  }
  const exportDocumentMarkdown = () => {
    if (!selectedArtifact) return
    const documentTitle = selectedArtifact.title ?? 'Product document'
    let markdown = `# ${documentTitle}\n\n`
    if (selectedArtifact.type === 'prd') {
      const document = selectedArtifact.content.prd as Partial<EditablePrd> & {
        evidence?: Array<{ excerpt?: string; source?: string; sentiment?: string | null }>
      } | undefined
      if (!document) return
      markdown += `## Problem\n\n${document.problem ?? ''}\n\n## Proposed solution\n\n${document.proposed_solution ?? ''}\n`
      markdown += markdownList('Goals', document.goals)
      markdown += markdownList('Requirements', document.requirements)
      markdown += markdownList('Acceptance criteria', document.acceptance_criteria)
      markdown += markdownList('Success metrics', document.success_metrics)
      markdown += markdownList('Risks', document.risks)
      markdown += markdownList('Open questions', document.open_questions)
      if (document.evidence?.length) {
        markdown += `\n## Supporting feedback\n\n${document.evidence.map(item =>
          `- ${item.sentiment ?? 'Unlabeled'}: "${item.excerpt ?? ''}" (${item.source ?? 'Workspace feedback'})`,
        ).join('\n')}\n`
      }
    } else {
      const sourceStories = Array.isArray(selectedArtifact.content.stories) ? selectedArtifact.content.stories : []
      markdown += sourceStories.filter(isObject).map((story, index) => {
        const criteria = Array.isArray(story.acceptance_criteria) ? story.acceptance_criteria.filter((item): item is string => typeof item === 'string') : []
        const evidence = Array.isArray(story.evidence_ids) ? story.evidence_ids.filter((item): item is string => typeof item === 'string') : []
        return `## ${String(story.title ?? `Story ${index + 1}`)}\n\n${String(story.story ?? '')}\n\n**For:** ${String(story.user_role ?? '')}\n\n**Business value:** ${String(story.business_value ?? '')}\n\n**Priority:** ${String(story.priority ?? 'medium')}\n${markdownList('Acceptance criteria', criteria)}${evidence.length ? `\n**Evidence IDs:** ${evidence.join(', ')}\n` : ''}`
      }).join('\n')
    }
    const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = window.document.createElement('a')
    link.href = url
    link.download = `${documentTitle.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '').toLowerCase() || 'product-document'}.md`
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 0)
  }
  const createJira = async (story: typeof stories[number]) => { if (!window.confirm('Create this user story as a Jira issue?')) return; try { const result = await api.createJiraIssue(workspaceId, { summary: story.title ?? title, description: story.story ?? '', acceptance_criteria: story.acceptance_criteria ?? [], create: true }); setJiraStatus(result.created ? `Jira issue created: ${String(result.key ?? result.url ?? 'success')}` : 'Jira draft prepared. Configure Jira access to create it.') } catch (requestError) { setJiraStatus(requestError instanceof Error ? requestError.message : 'Unable to create Jira issue.') } }
  const hasSavedDocuments = savedPrds.length > 0 || savedStories.length > 0
  return <div className="page">
    <PageHeader title="PRDs & User Stories" description="Generate evidence-backed product requirements and development-ready stories." />
    {historyError && <p className="auth-error" role="alert">{historyError}</p>}
    {!empty && <ProductSentimentSnapshot context={currentWorkspaceContext} heading="Workspace sentiment guiding product documents" />}
    {hasSavedDocuments && <section className="report-history">
      <div className="report-history-head"><div><h2>Saved product documents</h2><p>Stored in this workspace and available after sign-in</p></div><span className="chart-chip">{savedPrds.length + savedStories.length} documents</span></div>
      <div className="report-history-list">
        {savedPrds.map(item => <button className={`report-history-item ${selectedArtifact?.id === item.id ? 'active' : ''}`} key={item.id} onClick={() => { setTitle(item.title ?? ''); setResult(item.content); setStoryResult(null); setSelectedArtifact(item); setEditingDocument(false); void loadArtifactVersions(item.id) }}><span className="report-history-icon"><FileText size={16} /></span><span><strong>{item.title ?? 'Product requirements document'}</strong><small>Product requirements · v{item.version ?? 1} · {item.updated_at ? new Date(item.updated_at).toLocaleString() : item.created_at ? new Date(item.created_at).toLocaleString() : 'Saved'}</small></span><ChevronRight size={16} /></button>)}
        {savedStories.map(item => <button className={`report-history-item ${selectedArtifact?.id === item.id ? 'active' : ''}`} key={item.id} onClick={() => { setTitle(item.title ?? ''); setStoryResult(item.content); setResult(null); setSelectedArtifact(item); setEditingDocument(false); void loadArtifactVersions(item.id) }}><span className="report-history-icon"><Users size={16} /></span><span><strong>{item.title ?? 'User stories'}</strong><small>User stories · v{item.version ?? 1} · {item.updated_at ? new Date(item.updated_at).toLocaleString() : item.created_at ? new Date(item.created_at).toLocaleString() : 'Saved'}</small></span><ChevronRight size={16} /></button>)}
      </div>
    </section>}
    {empty && !hasSavedDocuments ? <EmptyState title="No evidence for a PRD" detail="Import feedback before generating a product requirement document." action="Import feedback" onClick={onImport} /> : <div className="card prd-studio">
      {empty && hasSavedDocuments && <p className="manager-empty">Import feedback to generate new documents. Your saved documents remain editable and available above.</p>}
      {!editingDocument && <label>PRD focus<input value={title} onChange={event => setTitle(event.target.value)} placeholder={suggestedTitle} minLength={3} maxLength={200} /></label>}
      {!editingDocument && <p className="muted">The suggested focus ranks themes with more negative mentions first. PRDs and stories include the workspace sentiment baseline and cited feedback, then save to this workspace.</p>}
      {!empty && !editingDocument && <div className="inline-controls"><button className="button primary" onClick={() => void create()} disabled={busy}>{busy ? 'Generating…' : 'Generate PRD from workspace sentiment'} <FileText size={16} /></button>{prd && <button className="button secondary" onClick={() => void createStories()} disabled={busy}>Generate user stories <Users size={16} /></button>}</div>}
      {selectedArtifact && (result || storyResult) && <div className="artifact-workflow-controls">
        {!editingDocument ? <button className="button secondary" type="button" onClick={beginDocumentEdit} disabled={artifactBusy}>Edit document</button> : <>
          <button className="button primary" type="button" onClick={() => void saveDocument()} disabled={artifactBusy}>{artifactBusy ? 'Saving…' : 'Save new version'}</button>
          <button className="button secondary" type="button" onClick={() => setEditingDocument(false)} disabled={artifactBusy}>Cancel</button>
        </>}
        <button className="button secondary" type="button" onClick={exportDocumentMarkdown} disabled={editingDocument}>Export Markdown</button>
        <span>Version {selectedArtifact.version ?? 1}</span>
      </div>}
      {artifactVersionError && <p className="auth-error" role="alert">{artifactVersionError}</p>}
      {artifactVersions.length > 0 && selectedArtifact && <details className="artifact-version-history">
        <summary>Version history · {artifactVersions.length} previous {artifactVersions.length === 1 ? 'version' : 'versions'}</summary>
        <div>{artifactVersions.map(version => <div className="artifact-version-row" key={version.version}>
          <span><strong>Version {version.version}</strong><small>{version.title} · {version.created_at ? new Date(version.created_at).toLocaleString() : 'Saved'}</small></span>
          <button className="text-button" type="button" onClick={() => void restoreDocumentVersion(version.version)} disabled={artifactBusy}>Restore</button>
        </div>)}</div>
      </details>}
      {editingDocument && selectedArtifact?.type === 'prd' && draftPrd && <div className="artifact-editor">
        <label>Document title<input value={draftTitle} onChange={event => setDraftTitle(event.target.value)} maxLength={200} /></label>
        <label>Problem<textarea value={draftPrd.problem} onChange={event => setDraftPrd(current => current ? { ...current, problem: event.target.value } : current)} rows={4} /></label>
        <label>Proposed solution<textarea value={draftPrd.proposed_solution} onChange={event => setDraftPrd(current => current ? { ...current, proposed_solution: event.target.value } : current)} rows={4} /></label>
        {([
          ['Goals', 'goals'],
          ['Requirements', 'requirements'],
          ['Acceptance criteria', 'acceptance_criteria'],
          ['Success metrics', 'success_metrics'],
          ['Risks', 'risks'],
          ['Open questions', 'open_questions'],
        ] as const).map(([label, key]) => <label key={key}>{label}<textarea value={draftPrd[key].join('\n')} onChange={event => setDraftPrd(current => current ? { ...current, [key]: event.target.value.split('\n') } : current)} rows={4} /></label>)}
        <p className="muted">Evidence citations and the sentiment snapshot are preserved as generated and cannot be edited.</p>
      </div>}
      {editingDocument && selectedArtifact?.type === 'user-stories' && <div className="artifact-editor">
        <label>Document title<input value={draftTitle} onChange={event => setDraftTitle(event.target.value)} maxLength={200} /></label>
        {draftStories.map((story, index) => <section className="artifact-story-editor" key={story.id ?? index}>
          <h3>Story {index + 1}</h3>
          <label>Title<input value={story.title} onChange={event => updateDraftStory(index, 'title', event.target.value)} maxLength={500} /></label>
          <label>User story<textarea value={story.story} onChange={event => updateDraftStory(index, 'story', event.target.value)} rows={3} /></label>
          <label>User role<input value={story.user_role} onChange={event => updateDraftStory(index, 'user_role', event.target.value)} /></label>
          <label>Business value<textarea value={story.business_value} onChange={event => updateDraftStory(index, 'business_value', event.target.value)} rows={2} /></label>
          <label>Priority<select value={story.priority} onChange={event => updateDraftStory(index, 'priority', event.target.value)}><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></label>
          <label>Acceptance criteria<textarea value={story.acceptance_criteria.join('\n')} onChange={event => updateDraftStory(index, 'acceptance_criteria', event.target.value.split('\n'))} rows={4} /></label>
          {story.evidence_ids.length > 0 && <p className="muted">Preserved evidence IDs: {story.evidence_ids.join(', ')}</p>}
        </section>)}
        <p className="muted">Evidence citations are preserved as generated and cannot be edited.</p>
      </div>}
      {error && <p className="auth-error" role="alert">{error}</p>}
      {jiraStatus && <p className="muted" role="status">{jiraStatus}</p>}
      {!editingDocument && prd && <div className="prd-result">
        <span className="eyebrow">Evidence-backed draft</span><h2>{title}</h2>
        <ProductSentimentSnapshot context={result?.workspace_context as WorkspaceProductContext | undefined} heading="Sentiment and themes used for this PRD" />
        <h3>Problem</h3><p>{prd.problem}</p><h3>Proposed solution</h3><p>{prd.proposed_solution}</p>
        {prd.evidence?.length ? <section><h3>Supporting workspace evidence</h3><ul>{prd.evidence.map(item => <li key={item.id}><button className="feedback-open" onClick={() => onOpenEvidence(item.id)}><strong>{item.sentiment ?? 'Unlabeled'} · {item.source ?? 'Workspace feedback'}</strong>: {item.excerpt}</button></li>)}</ul></section> : null}
        {[['Goals', prd.goals], ['Requirements', prd.requirements], ['Acceptance criteria', prd.acceptance_criteria], ['Success metrics', prd.success_metrics], ['Risks', prd.risks], ['Open questions', prd.open_questions]].map(([label, values]) => Array.isArray(values) && values.length ? <section key={String(label)}><h3>{String(label)}</h3><ul>{values.map(value => <li key={String(value)}>{String(value)}</li>)}</ul></section> : null)}
      </div>}
      {!editingDocument && stories.length > 0 && <div className="prd-result">
        <span className="eyebrow">Development-ready stories</span>
        <ProductSentimentSnapshot context={storyResult?.workspace_context as WorkspaceProductContext | undefined} heading="Sentiment and themes used for these stories" />
        {stories.map((story, index) => <section key={story.id ?? `${story.title}-${index}`}>
          <h3>{story.title}</h3><p><strong>{story.story}</strong></p>{story.user_role && <p>For: {story.user_role}</p>}<p>{story.business_value}</p>
          <span className="tag">{story.priority ?? 'medium'} priority</span>{story.evidence_ids?.length ? <p className="muted">Evidence: {story.evidence_ids.map(id => <button className="text-button" key={id} onClick={() => onOpenEvidence(id)}>{id}</button>)}</p> : null}
          <h4>Acceptance criteria</h4><ul>{(story.acceptance_criteria ?? []).map(item => <li key={item}>{item}</li>)}</ul>
          <button className="button secondary" onClick={() => void createJira(story)}><ArrowUpRight size={15} />Create Jira issue</button>
        </section>)}
      </div>}
    </div>}
  </div>
}

function RoadmapPage({ workspaceId, themes, records, recordsLoading, recordsError, empty, onImport, filterControl, workspaceFilters }: {
  workspaceId: string
  themes: AnalyzedTheme[]
  records: FeedbackRecord[]
  recordsLoading: boolean
  recordsError: string
  empty: boolean
  onImport: () => void
  filterControl: React.ReactNode
  workspaceFilters: WorkspaceFilters
}) {
  const [result, setResult] = useState<Record<string, unknown> | null>(null)
  const [savedPlans, setSavedPlans] = useState<WorkspaceArtifact[]>([])
  const [historyError, setHistoryError] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [savingRoadmap, setSavingRoadmap] = useState(false)
  const [evidenceDialog, setEvidenceDialog] = useState<{ title: string; ids: string[] } | null>(null)
  const loadPlans = useCallback(async () => {
    try {
      const plans = await api.workspaceArtifacts(workspaceId, 'roadmap-plan')
      const matchingPlans = plans.filter(plan => JSON.stringify(plan.content.filters ?? {}) === JSON.stringify(workspaceFilters))
      setSavedPlans(matchingPlans)
      setHistoryError('')
      setResult(current => JSON.stringify(current?.filters ?? {}) === JSON.stringify(workspaceFilters)
        ? current : matchingPlans[0]?.content ?? null)
    } catch (requestError) {
      setHistoryError(requestError instanceof Error ? requestError.message : 'Unable to load saved roadmap plans.')
    }
  }, [workspaceId, workspaceFilters])
  useEffect(() => {
    if (!workspaceId) return
    const initialLoad = window.setTimeout(() => void loadPlans(), 0)
    return () => window.clearTimeout(initialLoad)
  }, [workspaceId, loadPlans])
  const plan = async () => {
    try {
      setBusy(true)
      setError('')
      setResult(await api.planRoadmap(workspaceId, { filters: workspaceFilters }))
      await loadPlans()
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to plan the roadmap.')
    } finally {
      setBusy(false)
    }
  }
  type RoadmapItemView = { id?: string; title?: string; horizon?: string; milestone?: string; rationale?: string; evidence_count?: number; score?: number; dependencies?: string[]; evidence_ids?: string[]; owner?: string; status?: string; target_date?: string; success_metric?: string; baseline_metric?: string; actual_result?: string; outcome_status?: string; jira_url?: string }
  const items = Array.isArray(result?.items) ? result.items as RoadmapItemView[] : []
  const roadmapArtifact = result?.artifact as { id?: string; version?: number } | undefined
  const updateExecutionField = (id: string, field: keyof RoadmapItemView, value: string) => {
    setResult(current => current && Array.isArray(current.items) ? {
      ...current,
      items: current.items.map(item => isObject(item) && item.id === id ? { ...item, [field]: value } : item),
    } : current)
  }
  const saveRoadmap = async () => {
    if (!result || !roadmapArtifact?.id || !roadmapArtifact.version) return
    try {
      setSavingRoadmap(true)
      setError('')
      const saved = await api.updateArtifact(workspaceId, roadmapArtifact.id, {
        title: 'Product roadmap',
        content: result,
        expected_version: roadmapArtifact.version,
      })
      setResult(saved.content)
      setSavedPlans(current => current.map(plan => plan.id === saved.id ? saved : plan))
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to save roadmap execution updates.')
    } finally {
      setSavingRoadmap(false)
    }
  }
  const horizons = ['Now', 'Next', 'Later']
  const exportRoadmap = () => downloadCsv('nexora-product-roadmap.csv', [
    ['Opportunity', 'Horizon', 'Milestone', 'Rationale', 'Evidence records', 'Score', 'Owner', 'Status', 'Target date', 'Success metric', 'Baseline metric', 'Actual result', 'Outcome status', 'Jira URL', 'Dependencies', 'Evidence record IDs'],
    ...items.map(item => [
      item.title ?? 'Untitled opportunity',
      item.horizon ?? '',
      item.milestone ?? '',
      item.rationale ?? '',
      item.evidence_count ?? 0,
      item.score ?? '',
      item.owner ?? '',
      item.status ?? 'planned',
      item.target_date ?? '',
      item.success_metric ?? '',
      item.baseline_metric ?? '',
      item.actual_result ?? '',
      item.outcome_status ?? 'not_measured',
      item.jira_url ?? '',
      (item.dependencies ?? []).join('; '),
      (item.evidence_ids?.length ? item.evidence_ids : themeEvidenceIds(themes, item.title ?? '', item.id)).join('; '),
    ]),
  ])
  const evidenceCount = items.reduce((sum, item) => sum + (item.evidence_count ?? 0), 0)
  return <div className="page">
    <PageHeader title="Product Roadmap" description="Turn scored customer opportunities into recommended delivery horizons and milestones." action={!empty ? <div className="inline-controls"><button className="button secondary" onClick={exportRoadmap} disabled={!items.length}><Download size={16} />Export roadmap CSV</button>{items.length > 0 && roadmapArtifact?.id && <button className="button secondary" onClick={() => void saveRoadmap()} disabled={savingRoadmap || busy}>{savingRoadmap ? 'Saving…' : 'Save execution updates'} <Check size={16} /></button>}<button className="button primary" onClick={() => void plan()} disabled={busy}>{busy ? 'Planning…' : 'Recommend roadmap'} <Flag size={16} /></button></div> : undefined} />
    {filterControl}
    {historyError && <p className="auth-error" role="alert">{historyError}</p>}
    {savedPlans.length > 0 && <section className="report-history"><div className="report-history-head"><div><h2>Saved roadmap plans</h2><p>Generated plans are stored in this workspace</p></div><span className="chart-chip">{savedPlans.length} plans</span></div><div className="report-history-list">{savedPlans.map(item => <button className={`report-history-item ${result === item.content ? 'active' : ''}`} key={item.id} onClick={() => setResult(item.content)}><span className="report-history-icon"><Flag size={16} /></span><span><strong>{item.title ?? 'Roadmap plan'}</strong><small>{item.created_at ? new Date(item.created_at).toLocaleString() : 'Saved roadmap'}</small></span><ChevronRight size={16} /></button>)}</div></section>}
    {empty && !savedPlans.length ? <EmptyState title="No roadmap evidence yet" detail="Import and analyze feedback before requesting milestone recommendations." action="Import feedback" onClick={onImport} /> : items.length ? <>
      <section className="roadmap-overview" aria-label="Roadmap delivery sequence">
        <div className="roadmap-overview-heading"><div><span className="eyebrow">Recommended delivery sequence</span><h2>From customer evidence to delivery</h2></div><span className="chart-chip">{items.length} opportunities · {evidenceCount} evidence records</span></div>
        <div className="roadmap-flow">{horizons.map((horizon, index) => {
          const count = items.filter(item => item.horizon === horizon).length
          const share = items.length ? Math.round(count / items.length * 100) : 0
          return <div className="roadmap-flow-step" key={horizon}>
            <span className="roadmap-flow-number">{String(index + 1).padStart(2, '0')}</span>
            <div className="roadmap-flow-content"><small>PHASE {index + 1}</small><strong>{horizon}</strong><span>{count} {count === 1 ? 'opportunity' : 'opportunities'} · {share}% of plan</span><div className="roadmap-flow-track"><i style={{ width: `${share}%` }} /></div></div>
            {index < horizons.length - 1 && <ArrowRight className="roadmap-flow-arrow" size={18} aria-hidden="true" />}
          </div>
        })}</div>
      </section>
      <div className="roadmap-board">{horizons.map(horizon => <section className="roadmap-column" key={horizon}><div className="roadmap-column-head"><div><h2>{horizon}</h2><p>{horizon === 'Now' ? 'Highest evidence and score' : horizon === 'Next' ? 'Ready to validate' : 'Future opportunities'}</p></div><span className="column-count">{items.filter(item => item.horizon === horizon).length}</span></div>{items.filter(item => item.horizon === horizon).map(item => {
        const title = item.title ?? 'Untitled opportunity'
        const ids = item.evidence_ids?.length ? item.evidence_ids : themeEvidenceIds(themes, title, item.id)
        return <article className="roadmap-item" key={item.id ?? title}>
          <div className="roadmap-item-head"><span className="priority medium">{item.score?.toFixed(1) ?? '—'} score</span><span className="muted">{item.evidence_count ?? 0} records</span></div>
          <h3>{title}</h3><p>{item.milestone}</p><small>{item.rationale}</small>
          {item.dependencies?.length ? <div className="roadmap-dependencies"><strong>Depends on</strong><span>{item.dependencies.join(', ')}</span></div> : null}
          {(item.baseline_metric || item.actual_result || item.outcome_status && item.outcome_status !== 'not_measured') && <div className="roadmap-outcome-summary">
            <span><strong>Outcome:</strong> {(item.outcome_status ?? 'not_measured').replace(/_/g, ' ')}</span>
            {item.baseline_metric && <span><strong>Baseline:</strong> {item.baseline_metric}</span>}
            {item.actual_result && <span><strong>Actual:</strong> {item.actual_result}</span>}
          </div>}
          <details className="roadmap-execution"><summary>Execution tracking</summary><div className="roadmap-execution-fields">
            <label>Owner<input value={item.owner ?? ''} maxLength={120} onChange={event => updateExecutionField(item.id ?? title, 'owner', event.target.value)} placeholder="Assign an owner" /></label>
            <label>Status<select value={item.status ?? 'planned'} onChange={event => updateExecutionField(item.id ?? title, 'status', event.target.value)}><option value="backlog">Backlog</option><option value="planned">Planned</option><option value="in_progress">In progress</option><option value="blocked">Blocked</option><option value="done">Done</option></select></label>
            <label>Target date<input type="date" value={item.target_date ?? ''} onChange={event => updateExecutionField(item.id ?? title, 'target_date', event.target.value)} /></label>
            <label>Success metric<input value={item.success_metric ?? ''} maxLength={500} onChange={event => updateExecutionField(item.id ?? title, 'success_metric', event.target.value)} placeholder="Define the measurable outcome" /></label>
            <label>Baseline metric<input value={item.baseline_metric ?? ''} maxLength={500} onChange={event => updateExecutionField(item.id ?? title, 'baseline_metric', event.target.value)} placeholder="Starting value and measurement date" /></label>
            <label>Actual result<input value={item.actual_result ?? ''} maxLength={500} onChange={event => updateExecutionField(item.id ?? title, 'actual_result', event.target.value)} placeholder="Observed value and measurement date" /></label>
            <label>Outcome status<select value={item.outcome_status ?? 'not_measured'} onChange={event => updateExecutionField(item.id ?? title, 'outcome_status', event.target.value)}><option value="not_measured">Not measured</option><option value="in_progress">In progress</option><option value="achieved">Achieved</option><option value="missed">Missed</option></select></label>
            <label className="roadmap-jira-field">Jira link<input type="url" value={item.jira_url ?? ''} maxLength={500} onChange={event => updateExecutionField(item.id ?? title, 'jira_url', event.target.value)} placeholder="https://…" /></label>
          </div></details>
          <button className="roadmap-evidence-link" type="button" disabled={!ids.length} onClick={() => setEvidenceDialog({ title: `${title} feedback`, ids })}>View {ids.length} supporting feedback records <ArrowUpRight size={14} /></button>
        </article>
      })}</section>)}</div>
    </> : <div className="card empty-page"><div className="empty-illustration"><Flag size={24} /></div><h2>Generate a milestone plan</h2><p>The planner will score analyzed themes and group them into Now, Next, and Later horizons.</p><button className="button primary" onClick={() => void plan()}>Recommend roadmap</button></div>}
    {error && <p className="auth-error" role="alert">{error}</p>}
    {evidenceDialog && <FeedbackEvidenceDialog title={evidenceDialog.title} ids={evidenceDialog.ids} records={records} recordsLoading={recordsLoading} recordsError={recordsError} onClose={() => setEvidenceDialog(null)} />}
  </div>
}

function ReportsPage({ workspaceId, empty, analysisId, onOpenEvidence, onImport }: {
  workspaceId: string
  empty: boolean
  analysisId: string
  onOpenEvidence: (feedbackId: string) => void
  onImport: () => void
}) {
  const [result, setResult] = useState<Record<string, unknown> | null>(null)
  const [savedReports, setSavedReports] = useState<WorkspaceArtifact[]>([])
  const [error, setError] = useState('')
  const [historyError, setHistoryError] = useState('')
  const [busy, setBusy] = useState(false)
  const [trendGranularity, setTrendGranularity] = useState<'day' | 'week' | 'month'>('week')
  const loadSavedReports = useCallback(() => api.workspaceArtifacts(workspaceId, 'strategy-report').then(items => {
    setSavedReports(items)
    setResult(current => current ?? items[0]?.content ?? null)
    setHistoryError('')
  }).catch(requestError => setHistoryError(requestError instanceof Error ? requestError.message : 'Unable to load saved reports.')), [workspaceId])
  useEffect(() => {
    if (workspaceId) void loadSavedReports()
  }, [workspaceId, loadSavedReports])
  const generate = async () => {
    try {
      setBusy(true)
      setError('')
      const report = await api.strategyReport(workspaceId)
      setResult(report)
      await loadSavedReports()
      return report
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to generate the strategy report.')
      return null
    } finally {
      setBusy(false)
    }
  }
  const list = (key: string) => Array.isArray(result?.[key]) ? result?.[key] as string[] : []
  const analytics = result?.analytics && typeof result.analytics === 'object'
    ? result.analytics as Record<string, unknown> : {}
  const counts = analytics.counts && typeof analytics.counts === 'object'
    ? analytics.counts as Record<string, number> : {}
  const percentages = analytics.percentages && typeof analytics.percentages === 'object'
    ? analytics.percentages as Record<string, number> : {}
  const total = typeof analytics.total === 'number' ? analytics.total : 0
  const sentimentRows = [
    { name: 'Positive', count: counts.positive ?? 0, percentage: percentages.positive ?? 0, color: '#2d8a68' },
    { name: 'Neutral', count: counts.neutral ?? 0, percentage: percentages.neutral ?? 0, color: '#8795a8' },
    { name: 'Negative', count: counts.negative ?? 0, percentage: percentages.negative ?? 0, color: '#be4f5c' },
  ]
  const agentFindings = (Array.isArray(result?.agent_findings) ? result.agent_findings : [])
    .map(streamAgent).filter((agent): agent is MultiAgentAgent => agent !== null)
  const reportCitations = Array.isArray(result?.citations)
    ? result.citations as MultiAgentResult['citations'] : []
  const themeRows = Array.isArray(analytics.themes) ? analytics.themes as Array<Record<string, unknown>> : []
  const aspectRows = Array.isArray(analytics.aspects) ? analytics.aspects as Array<Record<string, unknown>> : []
  const insightRows = Array.isArray(analytics.insights) ? analytics.insights as Array<Record<string, unknown>> : []
  const trend = analytics.trend && typeof analytics.trend === 'object'
    ? analytics.trend as { granularity?: string; buckets?: Array<Record<string, unknown>> } : {}
  const trendRows = trend.buckets ?? []
  const trendGroups = analytics.trends && typeof analytics.trends === 'object'
    ? analytics.trends as Record<string, Array<Record<string, unknown>>> : {}
  const selectedTrend = trendGroups[trendGranularity]
    ?? (trendGranularity === trend.granularity ? trendRows : [])
  const reportingPeriod = result?.reporting_period && typeof result.reporting_period === 'object'
    ? result.reporting_period as { start?: string | null; end?: string | null } : {}
  const formatDate = (value?: string | null) => value ? new Date(value).toLocaleString() : 'Not available'
  const reportIsStale = Boolean(result?.analysis_id && analysisId && result.analysis_id !== analysisId)
  const exportCsv = async () => {
    setError('')
    const report = result ?? await generate()
    if (!report) return
    downloadCsv('nexora-verified-strategy-report.csv', strategyReportCsvRows(report, formatDate))
  }
  return <div className="page">
    <PageHeader title="Executive Strategy Reports" description="Summarize verified customer signal, saved agent findings, and recommended priorities." action={!empty || savedReports.length > 0 ? <div className="inline-controls report-actions"><button className="button secondary" onClick={() => void exportCsv()} disabled={busy}>{busy ? 'Generating…' : result ? 'Export CSV' : 'Generate & export CSV'}</button><button className="button secondary" onClick={() => result && window.print()} disabled={!result || busy}>Print / Save PDF</button>{!empty && <button className="button primary" onClick={() => void generate()} disabled={busy}>{busy ? 'Generating…' : 'Generate report'} <BarChart3 size={16} /></button>}</div> : undefined} />
    {empty && !savedReports.length ? <EmptyState title="No report data yet" detail="Import and analyze feedback before generating an executive strategy report." action="Import feedback" onClick={onImport} /> : <>
      <div className="report-history"><div className="report-history-head"><div><h2>Saved reports</h2><p>Generated reports are stored in this workspace</p></div><span className="chart-chip">{savedReports.length} reports</span></div>{historyError && <p className="auth-error" role="alert">{historyError}</p>}{savedReports.length ? <div className="report-history-list">{savedReports.map(report => <button className={`report-history-item ${result && report.content.executive_summary === result.executive_summary ? 'active' : ''}`} key={report.id} onClick={() => setResult(report.content)}><span className="report-history-icon"><FileText size={16} /></span><span><strong>{report.title ?? 'Executive strategy report'}</strong><small>{report.created_at ? new Date(report.created_at).toLocaleString() : 'Saved report'}</small></span><ChevronRight size={16} /></button>)}</div> : !historyError && <p className="manager-empty">No saved reports yet. Generate a report to keep it here.</p>}</div>
      {reportIsStale && <p className="report-snapshot-note" role="status">This saved report belongs to an earlier analysis. Generate a new report to include the latest workspace feedback.</p>}
      {result ? <div className="report-print-root">
        <div className="report-meta"><span>Generated {formatDate(typeof result.generated_at === 'string' ? result.generated_at : null)}</span><span>Analysis {String(result.analysis_id ?? 'not linked')}</span><span>Period {formatDate(reportingPeriod.start)} – {formatDate(reportingPeriod.end)}</span></div>
        <div className="metric-grid report-metrics">
          <MetricCard label="Feedback analyzed" value={String(total)} detail="Persisted classifier predictions" icon={<MessageSquare size={18} />} tone="blue" />
          {sentimentRows.map(item => <MetricCard key={item.name} label={`${item.name} sentiment`} value={`${item.percentage}%`} detail={`${item.count} records`} icon={<Sparkles size={18} />} tone={item.name === 'Positive' ? 'green' : item.name === 'Negative' ? 'amber' : 'blue'} />)}
        </div>
        <section className="card report-chart-card">
          <div className="card-heading"><div><h2>Verified sentiment distribution</h2><p>Counts and percentages from stored individual feedback predictions</p></div><span className="chart-chip">{total} classified</span></div>
          <div className="report-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={sentimentRows}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="name" /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="count" name="Feedback count" radius={[6, 6, 0, 0]}>{sentimentRows.map(item => <Cell key={item.name} fill={item.color} />)}</Bar></BarChart></ResponsiveContainer></div>
          <p className="report-policy">{String(analytics.classification_policy ?? 'Mixed language follows the configured classifier net-polarity rule.')}</p>
        </section>
        <div className="report-grid">
          <section className="card report-insight"><span className="eyebrow">Executive summary</span><h2>{String(result.executive_summary ?? '')}</h2><h3>Customer signal</h3><ul>{list('customer_signal').map(item => <li key={item}>{item}</li>)}</ul></section>
          <section className="card report-insight"><span className="eyebrow">Recommended strategy</span><h2>Strategic priorities</h2><ul>{list('strategic_priorities').map(item => <li key={item}>{item}</li>)}</ul><h3>Next steps</h3><ul>{list('recommended_next_steps').map(item => <li key={item}>{item}</li>)}</ul><h3>Risks</h3><ul>{list('risks').map(item => <li key={item}>{item}</li>)}</ul></section>
        </div>
        <section className="card report-agent-findings">
          <div className="card-heading"><div><h2>Four-agent findings</h2><p>Latest persisted agent execution available when this report was generated</p></div><span className="chart-chip">{agentFindings.length} roles available</span></div>
          {agentFindings.length ? <div className="report-agent-grid">{agentFindings.map(agent => <article className="report-agent-card" key={agent.role}><div><strong>{agent.role.replace(/_/g, ' ')}</strong><span>{agent.status} · {agent.processing_time_ms} ms</span></div>{agentFindingLines(agent).length ? <ul>{agentFindingLines(agent).slice(0, 5).map((line, index) => <li key={`${agent.role}-${index}`}>{line}</li>)}</ul> : <p>No structured findings were returned.</p>}{agent.warning && <small>{agent.warning}</small>}</article>)}</div> : <p className="manager-empty">No completed multi-agent run was saved for this workspace yet. Run AI Copilot first; no agent findings are fabricated in this report.</p>}
        </section>
        <section className="card report-agent-findings">
          <div className="card-heading"><div><h2>Supporting feedback evidence</h2><p>Customer excerpts attached to the saved multi-agent analysis</p></div><span className="chart-chip">{reportCitations.length} citations</span></div>
          {reportCitations.length ? <div className="copilot-citation-list">{reportCitations.map(citation => <blockquote key={citation.id}><p>“{citation.excerpt}”</p><footer><button type="button" className="citation-open" onClick={() => onOpenEvidence(citation.id)}>{citation.source} · Open feedback {citation.id}</button><span>{Math.round(citation.score * 100)}% relevance</span></footer></blockquote>)}</div> : <p className="manager-empty">No cited feedback is linked to this analysis.</p>}
        </section>
        <section className="report-detail-grid">
          <article className="card report-detail-card"><h2>Leading themes</h2>{themeRows.length ? <ul>{themeRows.slice(0, 6).map((item, index) => <li key={`${item.label}-${index}`}><strong>{String(item.label ?? 'Theme')}</strong><span>{Number(item.count ?? 0)} records</span></li>)}</ul> : <p>No theme groups were returned.</p>}</article>
          <article className="card report-detail-card"><h2>Aspect sentiment</h2>{aspectRows.length ? <ul>{aspectRows.slice(0, 6).map((item, index) => <li key={`${item.aspect}-${index}`}><strong>{String(item.aspect ?? 'Aspect')}</strong><span>{Number(item.mentions ?? 0)} mentions · {Number(item.positive ?? 0)} positive · {Number(item.negative ?? 0)} negative</span></li>)}</ul> : <p>No aspect sentiment was returned.</p>}</article>
          <article className="card report-detail-card report-trend-card">
            <div className="report-trend-heading"><h2>Sentiment trends</h2><div className="report-trend-controls">{(['day', 'week', 'month'] as const).map(granularity => <button key={granularity} className={trendGranularity === granularity ? 'active' : ''} onClick={() => setTrendGranularity(granularity)} aria-pressed={trendGranularity === granularity}>{granularity}</button>)}</div></div>
            {selectedTrend.length ? <>
              <div className="report-trend-chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={selectedTrend}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="bucket" tick={{ fontSize: 8 }} /><YAxis domain={[0, 100]} tick={{ fontSize: 8 }} /><Tooltip /><Area type="monotone" dataKey="positive_pct" name="Positive" stroke="#2d8a68" fill="#2d8a68" fillOpacity={0.12} /><Area type="monotone" dataKey="negative_pct" name="Negative" stroke="#be4f5c" fill="#be4f5c" fillOpacity={0.08} /></AreaChart></ResponsiveContainer></div>
              <ul>{selectedTrend.slice(-5).map((item, index) => <li key={`${item.bucket}-${index}`}><strong>{String(item.bucket ?? 'Period')}</strong><span>{Number(item.count ?? 0)} records · {String(item.positive_pct ?? 0)}% positive · {String(item.negative_pct ?? 0)}% negative</span></li>)}</ul>
            </> : <p>No dated feedback is available for this trend interval.</p>}
          </article>
        </section>
        <section className="card report-agent-findings">
          <div className="card-heading"><div><h2>Observed customer insights</h2><p>Evidence-led findings returned by the analysis pipeline</p></div><span className="chart-chip">{insightRows.length} findings</span></div>
          {insightRows.length ? <div className="insights-evidence-grid">{insightRows.map((item, index) => <article className="insights-evidence-card" key={`${item.type}-${item.title}-${index}`}><div className="insights-evidence-meta"><span className={`insight-type ${item.type === 'observed' ? 'observed' : 'inferred'}`}>{String(item.type ?? 'finding')}</span><span className="confidence-chip">{String(item.confidence ?? 'Unrated')} confidence</span></div><h3>{String(item.title ?? 'Customer finding')}</h3><p>{String(item.detail ?? 'No supporting detail was provided.')}</p><small>{Array.isArray(item.evidence_ids) ? item.evidence_ids.length : 0} linked records</small></article>)}</div> : <p className="manager-empty">No analysis findings met their evidence thresholds in this run.</p>}
        </section>
        <div className="report-provenance">Generated by {(result.provenance as { provider?: string; model?: string; fallback_used?: boolean } | undefined)?.provider ?? 'strategy service'} · {(result.provenance as { model?: string } | undefined)?.model ?? 'model unavailable'}{(result.provenance as { fallback_used?: boolean } | undefined)?.fallback_used ? ' · fallback used' : ''}</div>
      </div> : <div className="card empty-page"><div className="empty-illustration"><BarChart3 size={24} /></div><h2>Generate an executive summary</h2><p>The report will combine the persisted sentiment analysis, available agent findings, strategic priorities, risks, and next steps.</p><button className="button primary" onClick={() => void generate()} disabled={busy}>{busy ? 'Generating…' : 'Generate report'}</button></div>}
    </>}
    {error && <p className="auth-error" role="alert">{error}</p>}
  </div>
}

function WorkspaceSettingsPage({ workspaceId, onWorkspaceUpdated, onWorkspaceRefresh }: { workspaceId: string; onWorkspaceUpdated: (workspace: Workspace) => void; onWorkspaceRefresh: () => Promise<Record<string, unknown> | null> }) {
  const [section, setSection] = useState('Workspace profile')
  const [name, setName] = useState('Your workspace')
  const [description, setDescription] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [deleteConfirmation, setDeleteConfirmation] = useState('')
  const [account, setAccount] = useState<{ email?: string; role?: string; status?: string; feedback_limit?: number; copilot_feedback_limit?: number } | null>(null)
  const sections = ['Workspace profile', 'Data sources', 'Account preferences', 'Privacy & data']
  useEffect(() => { if (!workspaceId) return; Promise.all([api.listWorkspaces(), api.me()]).then(([items, profile]) => { const item = items.find(candidate => candidate.id === workspaceId); if (item) { setName(item.name); setDescription(item.description ?? '') } setAccount(profile) }).catch(error => setStatus(error instanceof Error ? error.message : 'Unable to load workspace settings.')) }, [workspaceId])
  const save = async () => { try { setBusy(true); setStatus(''); const updated = await api.updateWorkspace(workspaceId, { name, description }); onWorkspaceUpdated(updated); setStatus('Workspace settings saved.') } catch (error) { setStatus(error instanceof Error ? error.message : 'Unable to save workspace settings.') } finally { setBusy(false) } }
  const deleteWorkspaceData = async () => {
    try {
      setBusy(true)
      setStatus('')
      const result = await api.deleteWorkspaceData(workspaceId)
      setDeleteConfirmation('')
      await onWorkspaceRefresh()
      const deleted = Object.values(result.deleted_counts).reduce((sum, count) => sum + count, 0)
      setStatus(`Workspace feedback and derived data deleted (${deleted} records/items). Workspace access and membership were retained.`)
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Unable to delete workspace data.')
    } finally {
      setBusy(false)
    }
  }
  return <div className="page"><PageHeader title="Settings" description="Manage workspace preferences, account access, and data boundaries." /><div className="settings-grid"><div className="settings-nav">{sections.map(item => <button className={section === item ? 'active' : ''} onClick={() => setSection(item)} key={item}>{item}<ChevronRight size={16} /></button>)}</div><div className="card settings-card"><span className="eyebrow">NEXORA settings</span><h2>{section}</h2>{section === 'Workspace profile' ? <><p>These details are stored securely in the workspace backend.</p><label>Workspace name<input value={name} onChange={event => setName(event.target.value)} /></label><label>Workspace description<textarea value={description} onChange={event => setDescription(event.target.value)} rows={3} /></label><div className="settings-actions"><button className="button primary" onClick={save} disabled={busy || !name.trim()}>{busy ? 'Saving…' : 'Save changes'}</button></div></> : section === 'Data sources' ? <><p>Feedback is imported through the validated CSV/JSON pipeline and analyzed by the protected AI service.</p><div className="settings-stat"><strong>{account?.feedback_limit ?? 10} records</strong><span>Maximum feedback available to your role</span></div><div className="settings-stat"><strong>{account?.copilot_feedback_limit ?? account?.feedback_limit ?? 10} records</strong><span>Maximum records attached to Copilot requests</span></div></> : section === 'Account preferences' ? <><p>Your access is controlled by the account role selected and verified during sign-in.</p><div className="settings-stat"><strong>{account?.role ?? 'user'}</strong><span>Current role</span></div><div className="settings-stat"><strong>{account?.status ?? 'active'}</strong><span>Account status</span></div><p className="muted">Admin access is provisioned by administrators. Analyst accounts require approval before sign-in.</p></> : <><p>Workspace evidence stays scoped to authorized members. Deletion is explicit, audited, and limited to workspace owners or admins; there is no automatic retention purge.</p><div className="settings-stat"><strong>Protected</strong><span>Browser-to-AI direct access is disabled</span></div><div className="settings-stat"><strong>Validated</strong><span>Imports enforce schema, rating, duplicate, and role limits</span></div><div className="workspace-data-delete"><span className="eyebrow">Destructive action</span><h3>Delete workspace feedback and derived data</h3><p>This permanently removes feedback, import previews, analysis runs, agent runs, scoring runs, jobs, and generated artifacts. Workspace access and membership remain.</p><label>Type <strong>DELETE ALL WORKSPACE DATA</strong> to confirm<input value={deleteConfirmation} onChange={event => setDeleteConfirmation(event.target.value)} autoComplete="off" /></label><button className="button danger" onClick={() => void deleteWorkspaceData()} disabled={busy || deleteConfirmation !== 'DELETE ALL WORKSPACE DATA'}>{busy ? 'Deleting…' : 'Delete all workspace data'}</button></div></>}{status && <p className="muted" role="status">{status}</p>}</div></div></div>
}

function PageHeader({ title, description, action }: { title: string; description: string; action?: React.ReactNode }) { return <div className="page-header compact"><div><div className="eyebrow">Product intelligence</div><h1>{title}</h1><p>{description}</p></div>{action && <div className="header-actions">{action}</div>}</div> }
function SentimentBadge({ value }: { value: string }) {
  const normalized = value.toLowerCase()
  const Icon = normalized === 'positive' ? Smile : normalized === 'negative' ? Frown : normalized === 'neutral' ? Meh : CircleHelp
  const label = value ? `${value.slice(0, 1).toUpperCase()}${value.slice(1)}` : 'Unknown'
  return <span className={`sentiment-badge ${normalized}`}><Icon size={14} aria-hidden="true" />{label}</span>
}
function GenericPage({ page, description, onImport }: { page: PageKey; description: string; onImport: () => void }) {
  return <div className="page"><PageHeader title={page} description={description} /><div className="empty-page card"><h2>Section unavailable</h2><p>This section is not available in the current workspace.</p><button className="button primary" onClick={onImport}><Upload size={17} />Import feedback</button></div></div>
}

function ImportModal({ workspaceId, onClose, onImported, workspaceAnalysisBusy, workspaceAnalysisError, onRetryWorkspaceAnalysis }: {
  workspaceId: string
  onClose: () => void
  onImported: (fileName: string, result: { accepted: number; rejected: number; duplicates: number }) => void
  workspaceAnalysisBusy: boolean
  workspaceAnalysisError: string
  onRetryWorkspaceAnalysis: () => void
}) {
  const [step, setStep] = useState(1)
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string[]>([])
  const [importResult, setImportResult] = useState<{ accepted: number; rejected: number; duplicates: number } | null>(null)
  const [validation, setValidation] = useState<{ total: number; valid: number; invalid: number; duplicates: number; errors: Array<{ row: number; reason: string }> } | null>(null)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const selectFile = async (selected: File | null) => {
    setFile(selected)
    if (!selected) return
    try {
      const text = await selected.text()
      const rows = selected.name.toLowerCase().endsWith('.json') ? JSON.parse(text) : text.split(/\r?\n/).filter(Boolean).slice(0, 6)
      const samples = Array.isArray(rows) ? rows.slice(0, 5).map(row => typeof row === 'string' ? row : String(row.text ?? row.comment ?? row.feedback ?? JSON.stringify(row))) : []
      setPreview(samples)
      setStep(2)
      setStatus('')
    } catch {
      setPreview([])
      setStep(2)
      setStatus('The file preview could not be read locally. The backend will validate it when you confirm.')
    }
  }
  const importFile = async () => {
    if (!file || !workspaceId) { setStatus('Choose a file after your workspace loads.'); return }
    try {
      setBusy(true)
      const validated = await api.validateFeedback(workspaceId, file)
      setValidation(validated)
      if (!validated.valid) {
        setStatus(`No valid records were found. ${validated.invalid} rows need correction.`)
        return
      }
      const result = await api.confirmFeedbackImport(workspaceId, validated.import_id)
      setImportResult(result)
      setStatus(`${result.accepted} records imported, ${result.duplicates} duplicates, ${result.rejected + validated.invalid} rejected.`)
      onImported(file.name, result)
      setStep(3)
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Import failed.')
    } finally {
      setBusy(false)
    }
  }
  const footerStatus = workspaceAnalysisError
    ? workspaceAnalysisError
    : workspaceAnalysisBusy
      ? 'Feedback imported. Refreshing workspace sentiment and agents…'
      : importResult && importResult.accepted === 0
        ? 'No new feedback was added, so workspace agents were not rerun.'
        : importResult?.accepted
          ? 'Workspace sentiment and agent analyses are up to date.'
          : status || (step === 3 ? 'Review the import result, then continue.' : step === 4 ? 'You can reopen the imported data from any workspace tab.' : 'Review the sample before importing.')
  return (
    <div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget && !busy) onClose() }}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="import-title">
        <div className="modal-head">
          <div><span className="eyebrow">Feedback import</span><h2 id="import-title">Bring customer feedback into your workspace</h2></div>
          <button className="icon-btn" onClick={onClose} aria-label="Close import dialog" disabled={busy}><X size={19} /></button>
        </div>
        <div className="steps">
          {['Select file', 'Preview', 'Imported', 'Complete'].map((label, i) => (
            <div className={`step ${step > i + 1 ? 'done' : ''} ${step === i + 1 ? 'current' : ''}`} key={label}>
              <span>{step > i + 1 ? <Check size={14} /> : i + 1}</span>{label}
            </div>
          ))}
        </div>
        {step === 1 ? (
          <div className="dropzone">
            <div className="upload-icon"><Upload size={22} /></div>
            <h3>Choose a CSV or JSON file</h3>
            <p>Upload customer feedback, reviews, tickets, or feature requests.</p>
            <label className="button primary">Choose file<input type="file" accept=".csv,.json,text/csv,application/json" hidden onChange={event => void selectFile(event.target.files?.[0] ?? null)} /></label>
            <small>CSV or JSON files up to 25 MB</small>
          </div>
        ) : step === 2 ? (
          <div className="import-preview">
            <div className="success-panel"><Check size={18} /><div><strong>{file?.name ?? 'Selected file'} is ready to review</strong><p>Review a sample, then confirm with backend validation.</p></div></div>
            {validation && <div className="import-counts"><strong>{validation.valid}<small>Valid</small></strong><strong>{validation.invalid}<small>Invalid</small></strong><strong>{validation.duplicates}<small>Duplicates</small></strong></div>}
            <h3>Preview ({preview.length} sample rows)</h3>
            {preview.length ? <ol className="preview-list">{preview.map((row, index) => <li key={`${index}-${row}`}>{row}</li>)}</ol> : <p className="muted">No preview rows were available. The backend will validate the file when you confirm.</p>}
            {validation?.errors.length ? <div className="auth-error">Rows needing attention: {validation.errors.slice(0, 3).map(error => `#${error.row} ${error.reason}`).join(' · ')}</div> : null}
            <p className="muted">Accepted text columns: text, comment, feedback, feedback_text, or message.</p>
          </div>
        ) : step === 3 ? (
          <div className="import-result">
            <div className="success-panel"><Check size={20} /><div><strong>Feedback imported successfully</strong><p>{file?.name} has been added to this workspace. Sentiment and workspace agents refresh automatically.</p></div></div>
            <div className="import-counts"><strong>{importResult?.accepted ?? 0}<small>Imported</small></strong><strong>{importResult?.duplicates ?? 0}<small>Duplicates</small></strong><strong>{importResult?.rejected ?? 0}<small>Rejected</small></strong></div>
          </div>
        ) : (
          <div className="import-result">
            <div className="success-panel"><Check size={20} /><div><strong>Import complete</strong><p>Your feedback is available in Feedback, Insights, Prioritization, Roadmap, and Reports.</p></div></div>
            <button className="button primary" onClick={onClose}>View workspace</button>
          </div>
        )}
        <div className="modal-foot">
          <span className={workspaceAnalysisError ? 'auth-error' : 'muted'} role={workspaceAnalysisError ? 'alert' : workspaceAnalysisBusy ? 'status' : undefined}>{footerStatus}</span>
          <div>
            {step < 3 && <button className="button secondary" onClick={onClose} disabled={busy}>Cancel</button>}
            {step === 2 && <button className="button primary" onClick={importFile} disabled={busy}>{busy ? 'Validating and importing…' : `Confirm import ${file?.name ?? 'file'}`}</button>}
            {step >= 3 && workspaceAnalysisError && <button className="button secondary" onClick={onRetryWorkspaceAnalysis}>Retry workspace analysis</button>}
            {step === 3 && <button className="button primary" onClick={() => setStep(4)}>Continue</button>}
            {step === 4 && <button className="button secondary" onClick={onClose}>Close</button>}
          </div>
        </div>
      </div>
    </div>
  )
}

export default App
