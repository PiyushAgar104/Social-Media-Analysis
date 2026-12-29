import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import axios from 'axios'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useEffect, useMemo, useState } from 'react'

type Mode = 'live' | 'demo'

type Kpi = {
  label: string
  value: string
  change: string
  trend: 'up' | 'down' | 'neutral'
}

type TrendPoint = {
  time: string
  volume: number
  sentiment: number
  risk: number
}

type Trend = {
  name: string
  volume: number
  sentiment: number
  risk: number | null
  velocity: number | null
  signal: string
}

type AlertItem = {
  level: string
  title: string
  summary: string
  source: string
}

type FeedItem = {
  source: string
  author: string | null
  author_verified?: boolean | null
  title: string
  text: string
  url: string | null
  timestamp: string | null
  language: string | null
  likes: number | null
  comments: number | null
  shares?: number | null
  views: number | null
  location: string | null
  sentiment?: 'positive' | 'neutral' | 'negative'
}

type SourceStatus = {
  name: string
  status: string
  detail: string
}

type Geography = {
  region: string
  value: number
}

type DashboardResponse = {
  mode: string
  banner: string
  status_message: string
  last_updated?: string | null
  record_count?: number
  kpis: Kpi[]
  trend_series: TrendPoint[]
  trends: Trend[]
  alerts: AlertItem[]
  feed: FeedItem[]
  geography: Geography[]
  sources: SourceStatus[]
}

type Theme = 'dark' | 'light' | 'system'
type FeedFilter = 'all' | 'positive' | 'neutral' | 'negative'
type MediaAnalysis = {
  asset: string
  mediaType: 'Image' | 'Video'
  risk: number
  level: string
  deepfake: number
  manipulation: number
  authenticity: number
  metadata: string
  source: string
  visual: string
  audio: string
  verdict: string
  suspiciousFrames: number
  faceManipulation: number
  syncRisk: number
}

const rumours = [
  { claim: '“The national grid will be offline for 72 hours this weekend.”', type: 'Social post', risk: 86, misinformation: 91, confidence: 94, status: 'False', credibility: 'Low', platforms: 5, evidence: 'No primary-source confirmation; recycled 2024 image; coordinated repost timing.' },
  { claim: '“New battery storage plants are causing regional water contamination.”', type: 'Video + text', risk: 63, misinformation: 68, confidence: 81, status: 'Suspicious', credibility: 'Low', platforms: 3, evidence: 'Unverified footage location; claim conflicts with regulator reports.' },
  { claim: '“Grid operators are expanding emergency reserve capacity.”', type: 'News report', risk: 18, misinformation: 11, confidence: 89, status: 'Verified', credibility: 'High', platforms: 7, evidence: 'Matched operator release, filings, and independent reporting.' },
]

const defaultMediaAnalysis: MediaAnalysis = {
  asset: 'viral-grid-incident.mp4',
  mediaType: 'Video',
  risk: 78,
  level: 'HIGH',
  deepfake: 64,
  manipulation: 72,
  authenticity: 22,
  metadata: 'Anomalous',
  source: 'Low reliability',
  visual: 'Frame interpolation detected at 00:18–00:22',
  audio: 'Lip-sync drift detected in 3.4% of speech',
  verdict: 'High Risk — likely manipulated',
  suspiciousFrames: 14,
  faceManipulation: 69,
  syncRisk: 41,
}

const riskDistribution = [
  { name: 'Low risk', value: 42, color: '#34d399' },
  { name: 'Medium', value: 28, color: '#fbbf24' },
  { name: 'High', value: 21, color: '#fb7185' },
  { name: 'Critical', value: 9, color: '#a78bfa' },
]

const platformRisk = [
  { platform: 'X', claims: 42, confirmed: 18 },
  { platform: 'Reddit', claims: 31, confirmed: 16 },
  { platform: 'YouTube', claims: 24, confirmed: 11 },
  { platform: 'News', claims: 12, confirmed: 8 },
]

const spreadTimeline = [
  { time: '08:00', mentions: 420, platforms: 1 },
  { time: '09:00', mentions: 980, platforms: 2 },
  { time: '10:00', mentions: 2400, platforms: 4 },
  { time: '11:00', mentions: 4100, platforms: 5 },
  { time: '12:00', mentions: 5300, platforms: 6 },
]

const queryClient = new QueryClient()
const navigationItems = [
  { label: 'Dashboard', target: 'dashboard', icon: '▦' },
  { label: 'Intelligence Center', target: 'intelligence', icon: '◈' },
  { label: 'Live Trends', target: 'live-trends', icon: '⌁' },
  { label: 'Content Feed', target: 'content-feed', icon: '▤' },
  { label: 'Sentiment', target: 'sentiment', icon: '◉' },
  { label: 'Topics & Tags', target: 'topics', icon: '◇' },
  { label: 'Risk Analysis', target: 'risk-analysis', icon: '◌' },
  { label: 'Multimodal Lab', target: 'multimodal-lab', icon: '▣' },
  { label: 'Alerts', target: 'alerts', icon: '♧' },
  { label: 'Source Comparison', target: 'source-comparison', icon: '⌘' },
  { label: 'AI Insights', target: 'sentiment', icon: '✦' },
  { label: 'Settings', target: 'intelligence', icon: '⚙' },
]

const defaultDashboard: DashboardResponse = {
  mode: 'demo',
  banner: 'DEMO MODE — SIMULATED DATA',
  status_message: 'Demonstration data is enabled to preview the product experience.',
  kpis: [
    { label: 'Content signals', value: '38.6K', change: '+16.4%', trend: 'up' },
    { label: 'Positive sentiment', value: '68%', change: '+4.1%', trend: 'up' },
    { label: 'Misinformation risk', value: '24%', change: '-2.8%', trend: 'down' },
    { label: 'Geo coverage', value: '42 regions', change: '+7', trend: 'up' },
  ],
  trend_series: [
    { time: '00:00', volume: 500, sentiment: 58, risk: 21 },
    { time: '04:00', volume: 820, sentiment: 60, risk: 24 },
    { time: '08:00', volume: 1200, sentiment: 64, risk: 27 },
    { time: '12:00', volume: 1500, sentiment: 67, risk: 29 },
    { time: '16:00', volume: 1850, sentiment: 69, risk: 31 },
    { time: '20:00', volume: 2150, sentiment: 72, risk: 35 },
  ],
  trends: [
    { name: '#electionwatch', volume: 14200, sentiment: 64, risk: 48, velocity: 3.9, signal: 'Early surge' },
    { name: '#greenenergy', volume: 11800, sentiment: 72, risk: 31, velocity: 3.1, signal: 'Sustained growth' },
    { name: '#cybersecurity', volume: 9600, sentiment: 69, risk: 46, velocity: 2.9, signal: 'Watchlist' },
    { name: '#climatetech', volume: 8400, sentiment: 74, risk: 22, velocity: 2.6, signal: 'Momentum' },
  ],
  alerts: [
    { level: 'high', title: 'Narrative acceleration', summary: 'A misinformation cluster around energy policy is expanding across Reddit and news conversations.', source: 'Cross-platform' },
    { level: 'medium', title: 'Regional spike', summary: 'Mentions of grid resilience increased sharply in the Northeast and West Coast.', source: 'Geo intelligence' },
    { level: 'low', title: 'Sentiment shift', summary: 'Brand perception around logistics and supply chains is turning more positive in U.S. audiences.', source: 'Social listening' },
  ],
  feed: [
    { source: 'Reddit', author: 'u/marketpulse', title: 'Users tracking an unusually fast adoption curve in EV charging capacity discussions', text: 'The volume of discussion is accelerating, and claims are spreading faster across niche communities.', url: 'https://example.com/ev-charging', timestamp: '2026-09-20T10:24:00Z', language: 'en', likes: 820, comments: 110, shares: 42, views: 18500, location: 'United States' },
    { source: 'YouTube', author: 'GridSignal', title: 'Policy analysts debate resilience upgrades after recent outages', text: 'New commentary is surfacing across creator channels with rapid engagement growth.', url: 'https://example.com/grid-policy', timestamp: '2026-09-20T09:40:00Z', language: 'en', likes: 1760, comments: 194, shares: 88, views: 40200, location: 'Canada' },
    { source: 'Google News', author: 'Reuters', title: 'Energy storage investment heats up as grid operators look to resilience', text: 'Coverage is broadening beyond technical reporting into mainstream business analysis.', url: 'https://example.com/energy-storage', timestamp: '2026-09-20T08:12:00Z', language: 'en', likes: 430, comments: 58, shares: 26, views: 11200, location: 'United Kingdom' },
  ],
  geography: [
    { region: 'North America', value: 34 },
    { region: 'Europe', value: 26 },
    { region: 'Asia', value: 22 },
    { region: 'Middle East', value: 11 },
    { region: 'LATAM', value: 7 },
  ],
  sources: [
    { name: 'Reddit', status: 'Not Synced', detail: 'Synthetic preview records are not a live provider connection.' },
    { name: 'YouTube', status: 'Not Synced', detail: 'Synthetic preview records are not a live provider connection.' },
    { name: 'GDELT', status: 'Not Synced', detail: 'Synthetic preview records are not a live provider connection.' },
    { name: 'News RSS', status: 'Not Synced', detail: 'Synthetic preview records are not a live provider connection.' },
    { name: 'X', status: 'Not Synced', detail: 'Synthetic preview records are not a live provider connection.' },
  ],
}

const emptyDashboard: DashboardResponse = {
  ...defaultDashboard,
  mode: 'live',
  banner: 'LIVE MODE — NO DATA',
  status_message: 'Waiting for the first live provider sync.',
  last_updated: null,
  kpis: [],
  trend_series: [],
  trends: [],
  alerts: [],
  feed: [],
  geography: [],
  sources: [],
}

function getStatusClass(status: string): string {
  switch (status) {
    case 'Connected':
      return 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
    case 'Error':
      return 'border-amber-500/40 bg-amber-500/10 text-amber-300'
    case 'Syncing':
      return 'border-blue-500/40 bg-blue-500/10 text-blue-300'
    case 'Not Synced':
    case 'Not Configured':
    default:
      return 'border-slate-500/40 bg-slate-500/10 text-slate-300'
  }
}

function riskTone(score: number): string {
  if (score >= 75) return 'text-rose-300'
  if (score >= 45) return 'text-amber-300'
  return 'text-emerald-300'
}

function statusTone(status: string): string {
  if (status === 'False') return 'border-rose-500/40 bg-rose-500/10 text-rose-300'
  if (status === 'Suspicious') return 'border-amber-500/40 bg-amber-500/10 text-amber-300'
  return 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
}

function RiskGauge({ score, label }: { score: number; label: string }) {
  const radius = 42
  const circumference = 2 * Math.PI * radius
  const offset = circumference - (score / 100) * circumference
  return (
    <div className="relative h-32 w-32 shrink-0">
      <svg className="h-full w-full -rotate-90" viewBox="0 0 100 100">
        <circle cx="50" cy="50" r={radius} fill="none" stroke="currentColor" strokeWidth="8" className="text-slate-800" />
        <circle
          cx="50"
          cy="50"
          r={radius}
          fill="none"
          stroke="currentColor"
          strokeWidth="8"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          className={score >= 75 ? 'text-rose-400' : score >= 45 ? 'text-amber-400' : 'text-emerald-400'}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className={`text-2xl font-semibold ${riskTone(score)}`}>{score}</span>
        <span className="text-[10px] uppercase tracking-[0.16em] text-slate-400">{label}</span>
      </div>
    </div>
  )
}

async function fetchDashboard(mode: Mode): Promise<DashboardResponse> {
  const apiBase = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, '') ?? ''
  const { data } = await axios.get<DashboardResponse>(`${apiBase}/api/dashboard?mode=${mode}`)
  return data
}

function AppContents() {
  const [mode, setMode] = useState<Mode>('live')
  const [activeNav, setActiveNav] = useState('Dashboard')
  const [theme, setTheme] = useState<Theme>('light')
  const [feedPaused, setFeedPaused] = useState(false)
  const [platformFilter, setPlatformFilter] = useState('All')
  const [sentimentFilter, setSentimentFilter] = useState<FeedFilter>('all')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [uploadStatus, setUploadStatus] = useState('Ready for upload')
  const [uploadedAnalysis, setUploadedAnalysis] = useState<MediaAnalysis | null>(null)

  useEffect(() => {
    const root = document.documentElement
    const prefersLight = window.matchMedia('(prefers-color-scheme: light)').matches
    root.dataset.theme = theme === 'system' && prefersLight ? 'light' : theme === 'light' ? 'light' : 'dark'
  }, [theme])

  useEffect(() => () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl)
  }, [previewUrl])

  const { data, isLoading, error } = useQuery({
    queryKey: ['dashboard', mode],
    queryFn: () => fetchDashboard(mode),
    staleTime: 6000,
    refetchInterval: mode === 'live' && !feedPaused ? 30000 : false,
  })

  const dashboard = data ?? (mode === 'live' ? emptyDashboard : defaultDashboard)
  const streamRows = useMemo(() => dashboard.feed.map((item) => {
    const engagementCounts = [item.likes, item.comments, item.shares].filter((value): value is number => value !== null && value !== undefined)
    const topic = item.title.match(/#[\p{L}\p{N}_]+/u)?.[0] ?? item.title
    return {
      platform: item.source,
      topic,
      headline: item.title,
      author: item.author ?? 'Not provided by source',
      location: item.location ?? 'Not provided by source',
      sentiment: item.sentiment ?? 'neutral',
      credibility: item.author_verified === true ? 'Platform badge reported' : 'Not independently verified',
      risk: null,
      likes: item.likes,
      comments: item.comments,
      shares: item.shares ?? null,
      views: item.views,
      timestamp: item.timestamp,
      engagement: engagementCounts.length ? engagementCounts.reduce((sum, value) => sum + value, 0) : null,
      velocity: 'Not available',
      url: item.url,
      text: item.text,
    }
  }), [dashboard.feed])

  const filteredStreamRows = streamRows.filter((item) =>
    (platformFilter === 'All' || item.platform === platformFilter)
    && (sentimentFilter === 'all' || item.sentiment === sentimentFilter)
  )

  const analyticsRows = streamRows
  const analytics = useMemo(() => {
    const totalMentions = analyticsRows.length
    const engagement = analyticsRows.reduce((sum, item) => sum + (item.engagement ?? 0), 0)
    const positive = analyticsRows.filter((item) => item.sentiment === 'positive').length
    const negative = analyticsRows.filter((item) => item.sentiment === 'negative').length
    const neutral = analyticsRows.filter((item) => item.sentiment === 'neutral').length
    const topics = dashboard.trends.map((trend) => ({
      topic: trend.name,
      mentions: trend.volume,
      engagement: 0,
      sentiment: trend.sentiment,
      risk: null,
      velocity: 'Not available',
    }))
    const platformNames = [...new Set(analyticsRows.map((item) => item.platform))]
    const platformData = platformNames.map((platform) => ({
      platform,
      value: analyticsRows.filter((item) => item.platform === platform).length,
      engagement: analyticsRows.filter((item) => item.platform === platform).reduce((sum, item) => sum + (item.engagement ?? 0), 0),
      positive: analyticsRows.filter((item) => item.platform === platform && item.sentiment === 'positive').length,
      neutral: analyticsRows.filter((item) => item.platform === platform && item.sentiment === 'neutral').length,
      negative: analyticsRows.filter((item) => item.platform === platform && item.sentiment === 'negative').length,
    }))
    const platformContribution = platformData.map((item) => ({ name: item.platform, value: item.engagement }))
    const momentumByHour = new Map<string, Record<string, string | number>>()
    analyticsRows.forEach((item) => {
      if (!item.timestamp) return
      const hour = new Date(item.timestamp).toISOString().slice(0, 13)
      const point = momentumByHour.get(hour) ?? { time: hour }
      point[item.platform] = Number(point[item.platform] ?? 0) + 1
      momentumByHour.set(hour, point)
    })
    const momentumSeries = [...momentumByHour.values()].sort((a, b) => String(a.time).localeCompare(String(b.time)))
    const topicMomentum = topics.slice(0, 4).map((topic) => {
      const topicTerm = topic.topic.replace(/^#/, '').replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
      const topicPattern = new RegExp(`(^|[^a-z0-9])${topicTerm}([^a-z0-9]|$)`, 'i')
      const matchingRows = analyticsRows.filter((item) => topicPattern.test(`${item.headline} ${item.text ?? ''}`))
      const momentum = matchingRows.length
      return {
        topic: topic.topic,
        platforms: platformData.map((platform) => ({
          name: platform.platform,
          count: matchingRows.filter((item) => item.platform === platform.platform).length,
        })),
        momentum,
      }
    })
    const engagementByHour = new Map<string, number>()
    analyticsRows.forEach((item) => {
      if (!item.timestamp || item.engagement === null) return
      const hour = new Date(item.timestamp).toISOString().slice(0, 13)
      engagementByHour.set(hour, (engagementByHour.get(hour) ?? 0) + item.engagement)
    })
    return {
      totalMentions,
      engagement,
      activeTrends: topics.filter((item) => item.mentions > 0).length,
      rumours: 0,
      highRisk: 0,
      positive,
      negative,
      neutral,
      topics,
      platformData,
      platformContribution,
      rumourSpread: [],
      momentumSeries,
      topicMomentum,
      sentimentData: [
        { name: 'Positive', value: positive, color: '#16a34a' },
        { name: 'Neutral', value: neutral, color: '#64748b' },
        { name: 'Negative', value: negative, color: '#dc2626' },
      ],
      riskData: [
        { name: 'Not assessed', value: analyticsRows.length },
      ],
      engagementTrend: [...engagementByHour.entries()].sort(([a], [b]) => a.localeCompare(b))
        .map(([time, value]) => ({ time, engagement: value })),
    }
  }, [analyticsRows, dashboard.trends])

  function navigateToSection(item: (typeof navigationItems)[number]) {
    setActiveNav(item.label)
    if (item.target === 'multimodal-lab' && mode === 'live') {
      setMode('demo')
      window.setTimeout(() => {
        document.getElementById(item.target)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }, 100)
      return
    }
    document.getElementById(item.target)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  function handleFile(file: File | undefined) {
    if (!file) return
    const allowed = ['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/quicktime', 'video/x-msvideo']
    if (!allowed.includes(file.type)) {
      setUploadStatus('Unsupported file type. Use JPG, JPEG, PNG, WEBP, MP4, MOV, or AVI.')
      return
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setSelectedFile(file)
    setPreviewUrl(URL.createObjectURL(file))
    setUploadStatus('Uploaded — ready to analyze')
    setUploadedAnalysis(null)
  }

  function analyzeMedia() {
    if (!selectedFile) return
    const isVideo = selectedFile.type.startsWith('video/')
    const hash = selectedFile.size % 17
    setUploadedAnalysis({
      ...defaultMediaAnalysis,
      asset: selectedFile.name,
      mediaType: isVideo ? 'Video' : 'Image',
      risk: isVideo ? 78 + (hash % 5) : 68 + (hash % 9),
      level: isVideo ? 'HIGH' : 'MEDIUM',
      deepfake: isVideo ? 64 + (hash % 7) : 18 + (hash % 8),
      manipulation: isVideo ? 72 + (hash % 6) : 46 + (hash % 10),
      authenticity: isVideo ? 22 - (hash % 5) : 49 + (hash % 8),
      metadata: hash % 2 === 0 ? 'Anomalous' : 'No anomaly detected',
      source: hash % 3 === 0 ? 'Low reliability' : 'Unknown — not verified',
      visual: isVideo ? 'Frame interpolation detected in sampled sequence' : 'Compression pattern requires source confirmation',
      audio: isVideo ? 'Lip-sync drift detected in sampled speech' : 'Not applicable',
      verdict: isVideo ? 'High Risk — review before publication' : 'Medium Risk — source verification required',
      suspiciousFrames: isVideo ? 12 + (hash % 9) : 0,
      faceManipulation: isVideo ? 61 + (hash % 12) : 0,
      syncRisk: isVideo ? 35 + (hash % 15) : 0,
    })
    setUploadStatus('Demo analysis complete — deterministic file signal engine')
  }

  const analysis = uploadedAnalysis ?? defaultMediaAnalysis

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 transition-colors">
      <div className="dashboard-shell">
        <aside className="dashboard-sidebar">
          <div className="sidebar-brand">
            <span className="brand-mark">TT</span>
            <div>
              <div className="sidebar-eyebrow">TrendTrace</div>
              <div className="sidebar-title">INTELLIGENCE HUB</div>
            </div>
          </div>
          <nav className="sidebar-nav" aria-label="Primary navigation">
            {navigationItems.map((item) => (
              <button key={item.label} type="button" onClick={() => navigateToSection(item)} className={`sidebar-link ${activeNav === item.label ? 'active' : ''}`}>
                <span className="sidebar-icon">{item.icon}</span>
                <span>{item.label}</span>
                {item.label === 'Alerts' && dashboard.alerts.length > 0 && <span className="sidebar-badge">{dashboard.alerts.length}</span>}
              </button>
            ))}
          </nav>
          <div className="engine-card">
            <div className="engine-title"><span className="engine-dot" /> Real-Time Engine</div>
            <p>Polling configured provider APIs; live mode only shows records returned by those providers.</p>
          </div>
        </aside>
        <main id="dashboard" className="dashboard-main">
        <div className="topic-strip">
          <span className="topic-label">Topics to monitor</span>
          {['#AI Technology', '#OpenAI', '#Climate Change', '#Bitcoin', '#Semiconductor', '#Cybersecurity'].map((topic) => <span key={topic} className="topic-chip">{topic}</span>)}
        </div>
        <div className="mx-auto max-w-7xl">
        <header className="panel mb-6 overflow-hidden p-4 md:p-6">
          <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
            <div>
              <div className="mb-2 flex items-center gap-2 text-xs uppercase tracking-[0.28em] text-cyan-300/80">
                <span className="inline-flex h-2.5 w-2.5 rounded-full bg-cyan-400" />
                TrendTrace
              </div>
              <h1 className="text-2xl font-semibold tracking-tight md:text-4xl">SOCIAL INTELLIGENCE PLATFORM</h1>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2">
              <div className="flex items-center gap-2 rounded-full border border-cyan-500/30 bg-slate-900 p-1">
                {(['live', 'demo'] as const).map((option) => (
                  <button
                    key={option}
                    type="button"
                    onClick={() => setMode(option)}
                    className={`rounded-full px-4 py-2 text-sm font-medium transition ${
                      mode === option
                        ? 'bg-cyan-500 text-slate-950 shadow-lg shadow-cyan-500/20'
                        : 'text-slate-300 hover:bg-slate-800'
                    }`}
                  >
                    {option === 'live' ? 'LIVE MODE' : 'DEMO MODE'}
                  </button>
                ))}
              </div>
              <label className="flex items-center gap-2 rounded-full border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-300">
                <span>Theme</span>
                <select
                  value={theme}
                  onChange={(event) => setTheme(event.target.value as Theme)}
                  className="bg-transparent font-medium text-cyan-300 outline-none"
                >
                  <option value="dark">Dark</option>
                  <option value="light">Light</option>
                  <option value="system">System</option>
                </select>
              </label>
            </div>
          </div>
        </header>

        <section className="context-strip mb-6">
          <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
            <div>
              <div className="context-item"><span className="context-icon">▣</span><span>Connected sources:</span><strong>{dashboard.sources.filter((source) => source.status === 'Connected').map((source) => source.name).join(', ') || 'None'}</strong></div>
            </div>
            <div className="context-item"><span className="context-icon">▤</span><span>Persisted records:</span><strong>{(dashboard.record_count ?? analytics.totalMentions).toLocaleString()} · not independently verified</strong></div>
            <div className="context-item"><span className="context-icon green">◷</span><span>Last successful sync:</span><strong>{dashboard.last_updated ? new Date(dashboard.last_updated).toLocaleString() : 'Not yet synced'}</strong></div>
          </div>
        </section>

        {isLoading && <div className="mb-6 text-slate-300">Loading {mode === 'live' ? 'live provider records' : 'synthetic preview'}...</div>}
        {error && <div className="mb-6 rounded-lg border border-rose-200 bg-rose-50 p-3 text-rose-700">Unable to reach the data API. Check the backend deployment and API URL.</div>}

        <div className="mb-6 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {[
            { label: 'Persisted records', value: (dashboard.record_count ?? analytics.totalMentions).toLocaleString(), change: 'All stored records' },
            { label: 'Observed topics', value: analytics.activeTrends.toString(), change: 'Current sample' },
            { label: 'Positive sentiment estimate', value: analytics.positive.toString(), change: 'Keyword heuristic' },
            { label: 'Independent risk assessment', value: 'Not configured', change: 'No classifier' },
          ].map((metric) => (
            <article key={metric.label} className="panel p-4">
              <div className="flex items-center justify-between text-xs uppercase tracking-[0.18em] text-slate-400">
                <span>{metric.label}</span>
                <span
                  className="rounded-full border border-slate-500/40 bg-slate-500/10 px-2 py-0.5 text-[10px] font-medium text-slate-300"
                >
                  {metric.change}
                </span>
              </div>
              <div className="mt-4 text-3xl font-semibold text-white">{metric.value}</div>
            </article>
          ))}
        </div>

        <div className="mb-6 grid gap-6 xl:grid-cols-[1.75fr_1fr]">
          <div id="live-trends" className="panel p-4 md:p-5">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-lg font-semibold text-white">Observed records by source</h2>
                <p className="mt-1 text-sm text-slate-500">Counts by UTC hour, using provider timestamps. Not a forecast or velocity estimate.</p>
              </div>
              <span className="text-xs uppercase tracking-[0.18em] text-cyan-300">{mode === 'live' ? 'Provider data' : 'Synthetic preview'}</span>
            </div>

            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={analytics.momentumSeries}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="time" stroke="#64748b" interval="preserveStartEnd" tick={{ fontSize: 10 }} tickFormatter={(value: string) => `${value.slice(11)}:00`} />
                  <YAxis label={{ value: 'Records', angle: -90, position: 'insideLeft', fill: '#64748b' }} stroke="#64748b" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#ffffff',
                      border: '1px solid #e2e8f0',
                      borderRadius: '0.75rem',
                    }}
                  />
                  {analytics.platformData.map((platform, index) => (
                    <Line key={platform.platform} type="monotone" dataKey={platform.platform} name={platform.platform} stroke={['#111827', '#f97316', '#dc2626', '#2563eb', '#16a34a', '#7c3aed', '#0891b2', '#be123c'][index % 8]} strokeWidth={2.5} dot={{ r: 3 }} />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-500">
              {analytics.platformData.map((platform, index) => <span key={platform.platform}><span className="mr-2 inline-block h-2 w-5 rounded-full" style={{ backgroundColor: ['#111827', '#f97316', '#dc2626', '#2563eb', '#16a34a', '#7c3aed', '#0891b2', '#be123c'][index % 8] }} />{platform.platform}</span>)}
            </div>
            <div className="mt-5 border-t border-slate-100 pt-4">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-800">Top Trending Topics</h3>
                <span className="text-xs text-slate-500">Records matching topic terms</span>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-full text-left text-xs">
                  <thead className="text-[10px] uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="pb-2 pr-3">Topic</th>
                      {analytics.platformData.map((platform) => <th key={platform.platform} className="pb-2 pr-3">{platform.platform}</th>)}
                      <th className="pb-2">Matching records</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analytics.topicMomentum.map((topic) => (
                      <tr key={topic.topic} className="border-t border-slate-100">
                        <td className="py-2 pr-3 font-semibold text-slate-700">{topic.topic}</td>
                        {topic.platforms.map((platform) => <td key={`${topic.topic}-${platform.name}`} className="py-2 pr-3"><span className={platform.count > 0 ? 'text-blue-600' : 'text-slate-300'}>{platform.count || '—'}</span></td>)}
                        <td className="py-2 font-semibold text-slate-800">{topic.momentum.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          <div id="intelligence" className="panel p-4 md:p-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-white">Source status</h2>
              <span className="text-xs uppercase tracking-[0.18em] text-slate-400">{dashboard.sources.filter((source) => source.status === 'Connected').length} connected</span>
            </div>
            <div className="space-y-3">
              {dashboard.sources.map((source) => (
                <div key={source.name} className="rounded-xl border border-slate-700 bg-slate-900/70 p-3">
                  <div className="flex items-center justify-between gap-3">
                    <span className="font-medium text-slate-100">{source.name}</span>
                    <span className={`rounded-full border px-2 py-1 text-[10px] uppercase tracking-[0.18em] ${getStatusClass(source.status)}`}>
                      {source.status}
                    </span>
                  </div>
                  <p className="mt-2 text-sm text-slate-300">{source.detail}</p>
                </div>
              ))}
            </div>
          </div>
        </div>

        <section id="sentiment" className="panel mb-6 p-4 md:p-5">
          <div className="mb-5 flex items-center justify-between">
            <div>
              <h2 className="text-xl font-semibold text-slate-900">Analysis</h2>
              <p className="mt-1 text-sm text-slate-500">
                {mode === 'live' ? 'Calculated from the current provider records; sentiment is a simple keyword heuristic.' : 'Calculated from explicitly synthetic preview records.'}
              </p>
            </div>
            <span className="text-xs uppercase tracking-[0.16em] text-blue-600">{mode === 'live' ? 'Refreshes every 30s' : 'Synthetic preview'}</span>
          </div>
          <div className="grid gap-5 xl:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-white p-3">
              <h3 className="mb-2 text-sm font-semibold text-slate-800">Keyword sentiment estimate</h3>
              <div className="h-52">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={analytics.sentimentData} dataKey="value" nameKey="name" innerRadius={48} outerRadius={72} paddingAngle={3}>
                      {analytics.sentimentData.map((entry) => <Cell key={entry.name} fill={entry.color} />)}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="flex justify-center gap-4 text-xs text-slate-500">{analytics.sentimentData.map((item) => <span key={item.name}><span className="mr-1 inline-block h-2 w-2 rounded-full" style={{ backgroundColor: item.color }} />{item.name}: {item.value}</span>)}</div>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-3">
              <h3 className="mb-2 text-sm font-semibold text-slate-800">Platform distribution</h3>
              <div className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={analytics.platformData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="platform" stroke="#64748b" />
                    <YAxis allowDecimals={false} stroke="#64748b" />
                    <Tooltip />
                    <Bar dataKey="value" name="Items" fill="#2563eb" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-3">
              <h3 className="mb-2 text-sm font-semibold text-slate-800">Engagement trend</h3>
              <div className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={analytics.engagementTrend}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="time" stroke="#64748b" interval="preserveStartEnd" tick={{ fontSize: 10 }} tickFormatter={(value: string) => `${value.slice(11)}:00`} />
                    <YAxis stroke="#64748b" />
                    <Tooltip />
                    <Line type="monotone" dataKey="engagement" stroke="#2563eb" strokeWidth={2} dot={{ r: 3 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div id="risk-analysis" className="rounded-lg border border-slate-200 bg-white p-3">
              <h3 className="mb-2 text-sm font-semibold text-slate-800">Claim verification</h3>
              <div className="flex h-60 items-center justify-center rounded-md bg-slate-50 p-6 text-center text-sm text-slate-600">
                No independent claim-verification model is configured. Content is not scored as true, false, safe, or risky.
              </div>
            </div>
          </div>
        </section>

        <section id="source-comparison" className="panel mb-6 p-4 md:p-5">
          <div className="mb-5 flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
            <div>
              <div className="flex items-center gap-3">
                <h2 className="text-xl font-semibold text-slate-900">Multi-Platform Social Media Analytics</h2>
                <span className="rounded-full border border-blue-200 bg-blue-50 px-2 py-1 text-[10px] font-bold uppercase tracking-wide text-blue-700">{analytics.platformData.length} sources</span>
              </div>
              <p className="mt-1 text-sm text-slate-500">Compare counts, available engagement, and keyword sentiment from fetched records. Missing metrics are not inferred.</p>
            </div>
            <div className="flex flex-wrap gap-2 text-xs text-slate-500">
              {analytics.platformData.map(({ platform }) => <span key={platform} className="platform-label"><span className={`platform-icon platform-${platform.toLowerCase()}`}>{platform === 'YouTube' ? '▶' : platform === 'Reddit' ? '●' : platform === 'X' ? '𝕏' : platform === 'Instagram' ? '◎' : platform === 'Facebook' ? 'f' : platform === 'LinkedIn' ? 'in' : 'N'}</span>{platform}</span>)}
            </div>
          </div>
          <div className="grid gap-5 xl:grid-cols-2">
            <div className="viz-card">
              <h3 className="viz-title">Platform activity comparison</h3>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={analytics.platformData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="platform" stroke="#64748b" />
                    <YAxis stroke="#64748b" />
                    <Tooltip />
                    <Bar dataKey="value" name="Posts" fill="#2563eb" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="engagement" name="Engagement" fill="#60a5fa" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div className="viz-card">
              <h3 className="viz-title">Platform-wise sentiment</h3>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={analytics.platformData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="platform" stroke="#64748b" />
                    <YAxis allowDecimals={false} stroke="#64748b" />
                    <Tooltip />
                    <Bar dataKey="positive" stackId="sentiment" name="Positive" fill="#16a34a" />
                    <Bar dataKey="neutral" stackId="sentiment" name="Neutral" fill="#94a3b8" />
                    <Bar dataKey="negative" stackId="sentiment" name="Negative" fill="#dc2626" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div className="viz-card">
              <h3 className="viz-title">Risk scoring</h3>
              <div className="flex h-64 items-center justify-center rounded-md bg-slate-50 p-6 text-center text-sm text-slate-600">
                Not available: no independent risk classifier is connected.
              </div>
            </div>
            <div className="viz-card">
              <h3 className="viz-title">Platform contribution</h3>
              <div className="grid items-center gap-3 sm:grid-cols-[1fr_1fr]">
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={analytics.platformContribution} dataKey="value" nameKey="name" innerRadius={52} outerRadius={78} paddingAngle={3}>
                        {analytics.platformContribution.map((entry, index) => <Cell key={entry.name} fill={['#111827', '#ff4500', '#dc2626', '#2563eb', '#16a34a', '#7c3aed', '#0891b2', '#be123c'][index % 8]} />)}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
                <div className="space-y-2 text-xs">{analytics.platformContribution.map((item, index) => <div key={item.name} className="flex items-center justify-between"><span className="flex items-center gap-2 text-slate-600"><span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: ['#111827', '#ff4500', '#dc2626', '#2563eb', '#16a34a', '#7c3aed', '#0891b2', '#be123c'][index % 8] }} />{item.name}</span><strong className="text-slate-800">{Math.round((item.value / Math.max(analytics.engagement, 1)) * 100)}%</strong></div>)}</div>
              </div>
            </div>
          </div>
          <div className="viz-card mt-5">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h3 className="viz-title">Records by source</h3>
                <p className="text-xs text-slate-500">Fetched item counts only; no cross-platform propagation is inferred.</p>
              </div>
              <span className="text-xs font-semibold text-blue-600">{analytics.totalMentions} records</span>
            </div>
            <div className="space-y-3">
              {analytics.platformData.map((item) => (
                <div key={item.platform} className="grid items-center gap-3 md:grid-cols-[100px_1fr_72px_72px_72px]">
                  <div className="flex items-center gap-2 text-sm font-semibold text-slate-700"><span className={`platform-icon platform-${item.platform.toLowerCase()}`}>{item.platform === 'YouTube' ? '▶' : item.platform === 'Reddit' ? '●' : item.platform === 'X' ? '𝕏' : 'N'}</span>{item.platform}</div>
                  <div className="h-3 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-blue-500" style={{ width: `${Math.min(100, item.value / Math.max(...analytics.platformData.map((row) => row.value), 1) * 100)}%` }} /></div>
                  <span className="text-xs text-slate-500">{item.value} records</span>
                  <span className="text-xs font-semibold text-blue-600">{item.engagement} known interactions</span>
                  <span className="text-xs text-slate-500">Risk not assessed</span>
                </div>
              ))}
            </div>
          </div>
        </section>

        <div className="mb-6 grid gap-6 xl:grid-cols-[1.2fr_0.8fr]">
          <div id="topics" className="panel p-4 md:p-5">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-lg font-semibold text-white">Trending Topics</h2>
                <p className="mt-1 text-sm text-slate-500">Topic frequency is counted from normalized fetched content; velocity is not available.</p>
              </div>
              <span className="text-xs uppercase tracking-[0.18em] text-blue-600">signal map</span>
            </div>
            <div className="overflow-x-auto">
              <table className="min-w-full border-separate border-spacing-y-2 text-left">
                <thead>
                  <tr className="text-xs uppercase tracking-[0.18em] text-slate-400">
                    <th className="pb-2 pr-4">Trend</th>
                    <th className="pb-2 pr-4">Volume</th>
                    <th className="pb-2 pr-4">Sentiment</th>
                    <th className="pb-2 pr-4">Risk</th>
                    <th className="pb-2 pr-4">Velocity</th>
                  </tr>
                </thead>
                <tbody>
                  {analytics.topics.map((trend) => (
                    <tr key={trend.topic} className="rounded-xl bg-slate-900/80 text-sm text-slate-200">
                      <td className="rounded-l-xl px-3 py-3">
                        <div className="font-medium text-white">{trend.topic}</div>
                        <div className="text-xs text-slate-400">Observed in fetched content</div>
                      </td>
                      <td className="px-3 py-3">{trend.mentions.toLocaleString()}</td>
                      <td className="px-3 py-3">{trend.sentiment}%</td>
                      <td className="px-3 py-3">Not assessed</td>
                      <td className="rounded-r-xl px-3 py-3">Not available</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="panel p-4 md:p-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-white">Geographic intelligence</h2>
              <span className="text-xs uppercase tracking-[0.18em] text-emerald-300">coverage</span>
            </div>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={dashboard.geography} layout="vertical" margin={{ left: 12, right: 12 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                  <XAxis type="number" stroke="#94a3b8" />
                  <YAxis type="category" dataKey="region" width={80} stroke="#94a3b8" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#020817',
                      border: '1px solid rgba(52, 211, 153, 0.25)',
                      borderRadius: '0.75rem',
                    }}
                  />
                  <Bar dataKey="value" radius={[0, 10, 10, 0]} fill="#34d399" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>

        <div className="mb-6 grid gap-6 xl:grid-cols-[0.95fr_1.05fr]">
          <div id="alerts" className="panel p-4 md:p-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-white">Risk alerts</h2>
              <span className="text-xs uppercase tracking-[0.18em] text-rose-300">priority</span>
            </div>
            <div className="space-y-3">
              {dashboard.alerts.length === 0 && (
                <p className="rounded-xl border border-slate-700 bg-slate-900/70 p-3 text-sm text-slate-300">
                  No verified risk-alerting model is configured. No claims are being classified.
                </p>
              )}
              {dashboard.alerts.map((alert) => (
                <div key={`${alert.title}-${alert.source}`} className="rounded-xl border border-slate-700 bg-slate-900/70 p-3">
                  <div className="flex items-center justify-between gap-3">
                    <span className={`rounded-full border px-2 py-1 text-[10px] uppercase tracking-[0.18em] ${
                      alert.level === 'high'
                        ? 'border-rose-500/40 bg-rose-500/10 text-rose-300'
                        : alert.level === 'medium'
                          ? 'border-amber-500/40 bg-amber-500/10 text-amber-300'
                          : 'border-sky-500/40 bg-sky-500/10 text-sky-300'
                    }`}>
                      {alert.level}
                    </span>
                    <span className="text-xs text-slate-400">{alert.source}</span>
                  </div>
                  <h3 className="mt-3 text-base font-semibold text-white">{alert.title}</h3>
                  <p className="mt-2 text-sm text-slate-300">{alert.summary}</p>
                </div>
              ))}
            </div>
          </div>

          <div id="content-feed" className="panel p-4 md:p-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-white">Live intelligence feed</h2>
              <span className="text-xs uppercase tracking-[0.18em] text-cyan-300">{mode === 'live' ? 'Fetched records' : 'Synthetic preview'}</span>
            </div>
            <div className="space-y-3">
              {dashboard.feed.length === 0 && (
                <p className="rounded-xl border border-slate-700 bg-slate-900/70 p-3 text-sm text-slate-300">
                  No source records are available. Configure provider credentials or check the source sync errors.
                </p>
              )}
              {dashboard.feed.map((entry) => (
                <a
                  key={`${entry.source}-${entry.url ?? entry.title}`}
                  href={entry.url ?? undefined}
                  target="_blank"
                  rel="noreferrer"
                  className={`block rounded-xl border border-slate-700 bg-slate-900/75 p-3 transition ${entry.url ? 'hover:border-cyan-400/40 hover:bg-slate-800' : ''}`}
                >
                  <div className="mb-2 flex items-center justify-between gap-3">
                    <span className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2 py-1 text-[10px] uppercase tracking-[0.18em] text-cyan-200">
                      {entry.source}
                    </span>
                    <span className="text-xs text-slate-400">{entry.timestamp ? new Date(entry.timestamp).toLocaleString() : 'Timestamp unavailable'}</span>
                  </div>
                  <h3 className="text-base font-semibold text-white">{entry.title}</h3>
                  <p className="mt-2 text-sm text-slate-300">{entry.text}</p>
                  <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                    <span>By {entry.author ?? 'Not provided by source'}{entry.author_verified === true ? ' · platform-verified badge' : ' · identity not verified'}</span>
                    {entry.location && <span>Source location: {entry.location}</span>}
                    {entry.likes !== null && <span>{entry.likes.toLocaleString()} likes/upvotes</span>}
                    {entry.comments !== null && <span>{entry.comments.toLocaleString()} comments</span>}
                    {entry.shares != null && <span>{entry.shares.toLocaleString()} shares</span>}
                    {entry.views !== null && <span>{entry.views.toLocaleString()} views</span>}
                  </div>
                </a>
              ))}
            </div>
          </div>

          <section className="panel mb-6 p-4 md:p-5">
            <div className="mb-5 flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-xl font-semibold text-white">{mode === 'live' ? 'Social Media Intelligence' : 'Synthetic Preview Stream'}</h2>
                  <span className={`rounded-full border px-2 py-1 text-[10px] uppercase tracking-[0.18em] ${mode === 'live' && dashboard.feed.length ? 'border-emerald-400/40 bg-emerald-500/10 text-emerald-300' : 'border-slate-400/40 bg-slate-500/10 text-slate-500'}`}>{dashboard.feed.length ? dashboard.banner : 'No records'}</span>
                </div>
                <p className="mt-1 text-sm text-slate-400">{dashboard.status_message}</p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-xs text-slate-500">{dashboard.last_updated ? `Last source sync ${new Date(dashboard.last_updated).toLocaleTimeString()}` : 'No successful source sync yet'}</span>
                <button type="button" onClick={() => setFeedPaused((paused) => !paused)} className="button-secondary">
                  {feedPaused ? 'Resume updates' : 'Pause updates'}
                </button>
              </div>
            </div>
            <div className="mb-4 flex flex-wrap gap-2">
              {['All', ...new Set(streamRows.map((item) => item.platform))].map((platform) => (
                <button key={platform} type="button" onClick={() => setPlatformFilter(platform)} className={platformFilter === platform ? 'filter-button active' : 'filter-button'}>{platform}</button>
              ))}
              <span className="mx-1 border-l border-slate-300" />
              {(['all', 'positive', 'neutral', 'negative'] as const).map((sentiment) => (
                <button key={sentiment} type="button" onClick={() => setSentimentFilter(sentiment)} className={sentimentFilter === sentiment ? 'filter-button active' : 'filter-button'}>{sentiment}</button>
              ))}
            </div>
            <div className="grid gap-3">
              {filteredStreamRows.map((signal) => (
                <article key={`${signal.platform}-${signal.url ?? signal.headline}`} className="stream-row rounded-xl border border-slate-200 bg-white p-4 transition">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2 text-xs uppercase tracking-[0.16em] text-blue-600">
                        <span className={`platform-icon platform-${signal.platform.toLowerCase()}`}>{signal.platform === 'YouTube' ? '▶' : signal.platform === 'Reddit' ? '●' : signal.platform === 'X' ? '𝕏' : 'N'}</span>
                        {signal.platform}
                      </div>
                      <h3 className="mt-2 text-base font-semibold text-slate-900">{signal.headline}</h3>
                    </div>
                    <span className="text-xs text-slate-500">{signal.timestamp ? new Date(signal.timestamp).toLocaleString() : 'Timestamp unavailable'}</span>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs text-slate-600">
                    <span>Source: <strong>{signal.author}</strong></span>
                    <span>Topic: <strong>{signal.topic}</strong></span>
                    {signal.location !== 'Not provided by source' && <span>Source location: <strong>{signal.location}</strong></span>}
                    <span>Identity: <strong>{signal.credibility}</strong></span>
                    <span>Risk: <strong>Not assessed</strong></span>
                  </div>
                  <div className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-6">
                    <div><div className="metric-label">Known interactions</div><div className="metric-value">{signal.engagement?.toLocaleString() ?? 'Not provided'}</div></div>
                    <div><div className="metric-label">Likes/upvotes</div><div className="metric-value">{signal.likes?.toLocaleString() ?? 'Not provided'}</div></div>
                    <div><div className="metric-label">Comments</div><div className="metric-value">{signal.comments?.toLocaleString() ?? 'Not provided'}</div></div>
                    <div><div className="metric-label">Shares</div><div className="metric-value">{signal.shares?.toLocaleString() ?? 'Not provided'}</div></div>
                    <div><div className="metric-label">Keyword sentiment</div><div className="metric-value">{signal.sentiment} estimate</div></div>
                    <div><div className="metric-label">Velocity</div><div className="metric-value text-blue-600">{signal.velocity}</div></div>
                  </div>
                </article>
              ))}
            </div>
          </section>

          {mode === 'demo' && <div className="space-y-4">
          <section className="mb-6 grid gap-6 xl:grid-cols-[1.45fr_0.55fr]">
            <div className="panel p-4 md:p-5">
              <div className="mb-5 flex items-center justify-between">
                <div>
                  <h2 className="text-xl font-semibold text-white">Fake Rumour Detection</h2>
                  <p className="mt-1 text-sm text-slate-400">Claim-level verification across text, image, video, and social content.</p>
                  <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-500">
                    <span>Total rumours <strong className="text-slate-800">{analytics.rumours}</strong></span>
                    <span>Verified <strong className="text-emerald-600">{analytics.positive}</strong></span>
                    <span>Suspicious <strong className="text-amber-600">{analytics.neutral}</strong></span>
                    <span>Unverified <strong className="text-slate-700">{analytics.negative}</strong></span>
                    <span>High-risk <strong className="text-rose-600">{analytics.highRisk}</strong></span>
                  </div>
                </div>
                <span className="rounded-full border border-violet-400/30 bg-violet-500/10 px-3 py-1 text-xs uppercase tracking-[0.16em] text-violet-300">AI triage</span>
              </div>
              <div className="space-y-3">
                {rumours.map((rumour) => (
                  <article key={rumour.claim} className="rounded-xl border border-slate-700 bg-slate-900/70 p-4">
                    <div className="flex flex-col gap-4 lg:flex-row lg:items-center">
                      <RiskGauge score={rumour.risk} label="Risk" />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className={`rounded-full border px-2 py-1 text-[10px] uppercase tracking-[0.16em] ${statusTone(rumour.status)}`}>{rumour.status}</span>
                          <span className="text-xs text-slate-500">{rumour.type}</span>
                        </div>
                        <h3 className="mt-2 text-sm font-semibold leading-6 text-white">{rumour.claim}</h3>
                        <div className="mt-3 flex flex-wrap items-center gap-1 text-[10px] uppercase tracking-wide text-slate-500">
                          {['Claim', 'Source verification', 'Cross-platform matching', 'Media verification', 'Risk assessment', 'Final verdict'].map((step, stepIndex) => <span key={step} className="flex items-center gap-1"><span className={stepIndex < 4 ? 'text-blue-600' : 'text-slate-500'}>{step}</span>{stepIndex < 5 && <span>→</span>}</span>)}
                        </div>
                        <p className="mt-2 text-xs leading-5 text-slate-400"><span className="text-slate-300">Evidence:</span> {rumour.evidence}</p>
                        <div className="mt-3 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                          <span>Misinfo <strong className={riskTone(rumour.misinformation)}>{rumour.misinformation}%</strong></span>
                          <span>Confidence <strong className="text-cyan-300">{rumour.confidence}%</strong></span>
                          <span>Credibility <strong className="text-slate-200">{rumour.credibility}</strong></span>
                          <span>Matched on <strong className="text-violet-300">{rumour.platforms} platforms</strong></span>
                        </div>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </div>

            <div className="panel p-4 md:p-5">
              <h2 className="text-lg font-semibold text-white">Risk distribution</h2>
              <p className="mt-1 text-sm text-slate-400">Current claim queue by severity.</p>
              <div className="mt-3 h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie data={riskDistribution} dataKey="value" nameKey="name" innerRadius={52} outerRadius={78} paddingAngle={4}>
                      {riskDistribution.map((entry) => <Cell key={entry.name} fill={entry.color} />)}
                    </Pie>
                    <Tooltip contentStyle={{ backgroundColor: '#020817', border: '1px solid #334155', borderRadius: '0.75rem' }} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="space-y-2">
                {riskDistribution.map((item) => (
                  <div key={item.name} className="flex items-center justify-between text-sm">
                    <span className="flex items-center gap-2 text-slate-300"><span className="h-2 w-2 rounded-full" style={{ backgroundColor: item.color }} />{item.name}</span>
                    <span className="font-medium text-slate-100">{item.value}%</span>
                  </div>
                ))}
              </div>
            </div>
          </section>

          <section id="multimodal-lab" className="panel mb-6 p-4 md:p-5">
            <div className="mb-5 flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
              <div>
                <h2 className="text-xl font-semibold text-slate-900">Fake Rumour &amp; Media Verification</h2>
                <p className="mt-1 text-sm text-slate-500">Upload an image or video for a transparent demo analysis. No file leaves this browser.</p>
              </div>
              <span className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs uppercase tracking-[0.16em] text-blue-700">Demo analysis engine</span>
            </div>
            <label
              htmlFor="media-upload"
              className="flex min-h-36 cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed border-blue-200 bg-blue-50/40 p-6 text-center transition hover:border-blue-400 hover:bg-blue-50"
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => { event.preventDefault(); handleFile(event.dataTransfer.files[0]) }}
            >
              <span className="text-base font-semibold text-slate-800">Drag &amp; Drop Media Here</span>
              <span className="my-2 text-sm text-slate-500">OR</span>
              <span className="button-primary">Upload Image / Video</span>
              <span className="mt-3 text-xs text-slate-500">JPG, JPEG, PNG, WEBP, MP4, MOV, AVI</span>
              <input id="media-upload" type="file" accept=".jpg,.jpeg,.png,.webp,.mp4,.mov,.avi" className="sr-only" onChange={(event) => handleFile(event.target.files?.[0])} />
            </label>
            <div className="mt-4 grid gap-5 lg:grid-cols-[0.8fr_1.2fr]">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                {selectedFile && previewUrl ? (
                  selectedFile.type.startsWith('video/')
                    ? <video src={previewUrl} controls className="max-h-56 w-full rounded-md bg-slate-900 object-contain" />
                    : <img src={previewUrl} alt="Uploaded media preview" className="max-h-56 w-full rounded-md object-contain" />
                ) : (
                  <div className="flex h-40 items-center justify-center text-sm text-slate-400">Preview appears here after upload</div>
                )}
                <div className="mt-3 space-y-1 text-xs text-slate-500">
                  <div>File: <strong className="text-slate-700">{selectedFile?.name ?? '—'}</strong></div>
                  <div>Size: <strong className="text-slate-700">{selectedFile ? `${(selectedFile.size / 1024 / 1024).toFixed(2)} MB` : '—'}</strong></div>
                  <div>Type: <strong className="text-slate-700">{selectedFile?.type || '—'}</strong></div>
                  <div>Status: <strong className="text-blue-700">{uploadStatus}</strong></div>
                </div>
                <button type="button" disabled={!selectedFile} onClick={analyzeMedia} className="button-primary mt-4 w-full disabled:cursor-not-allowed disabled:opacity-40">Analyze Media</button>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-4">
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
                  <RiskGauge score={analysis.risk} label="Risk score" />
                  <div>
                    <div className="text-sm text-slate-500">{selectedFile ? analysis.asset : 'No upload selected — showing reference analysis'}</div>
                    <h3 className={`mt-1 text-lg font-semibold ${riskTone(analysis.risk)}`}>{analysis.risk}/100 · {analysis.level} RISK</h3>
                    <p className="mt-2 text-sm text-slate-600">{analysis.verdict}</p>
                  </div>
                </div>
                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  {[
                    ['Fake probability', `${analysis.manipulation}%`],
                    ['Authenticity score', `${analysis.authenticity}%`],
                    ['Manipulation probability', `${analysis.manipulation}%`],
                    ['Deepfake probability', `${analysis.deepfake}%`],
                    ['Source credibility', analysis.source],
                    ['Metadata anomaly', analysis.metadata],
                    ['Visual anomaly', analysis.visual],
                    ['Reverse/source verification', 'Not matched to a verified source'],
                  ].map(([label, value]) => <div key={label} className="rounded-md border border-slate-100 bg-slate-50 px-3 py-2"><div className="text-xs text-slate-500">{label}</div><div className="mt-1 text-sm font-medium text-slate-800">{value}</div></div>)}
                </div>
                {analysis.mediaType === 'Video' && <div className="mt-4 border-t border-slate-100 pt-4"><div className="mb-2 flex justify-between text-xs text-slate-500"><span>Frame anomaly timeline</span><span>{analysis.suspiciousFrames}% suspicious frames</span></div><div className="flex h-5 gap-1 overflow-hidden rounded bg-slate-100">{Array.from({ length: 24 }, (_, index) => <span key={index} className={`flex-1 ${index % 5 === 0 || index > 16 ? 'bg-rose-400' : 'bg-emerald-200'}`} />)}</div><div className="mt-2 text-xs text-slate-500">Face manipulation: {analysis.faceManipulation}% · Audio-video sync risk: {analysis.syncRisk}%</div></div>}
              </div>
            </div>
          </section>

          <section className="panel mb-6 p-4 md:p-5">
            <div className="mb-5 flex items-center justify-between">
              <div>
                <h2 className="text-xl font-semibold text-slate-900">Cross-Platform Rumour Tracking</h2>
                <p className="mt-1 text-sm text-slate-500">Similar claims are grouped into one traceable propagation cluster.</p>
              </div>
              <span className="text-xs uppercase tracking-[0.16em] text-blue-600">Cluster #104</span>
            </div>
            <div className="grid gap-5 lg:grid-cols-[1fr_1.2fr]">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                <div className="text-sm font-semibold text-slate-900">“The national grid will be offline for 72 hours”</div>
                <div className="mt-4 grid grid-cols-2 gap-3 text-sm">
                  <div><div className="metric-label">First detected</div><div className="metric-value">08:14 UTC</div></div>
                  <div><div className="metric-label">Latest activity</div><div className="metric-value">10:41 UTC</div></div>
                  <div><div className="metric-label">Spread velocity</div><div className="metric-value text-rose-600">4.8x / hour</div></div>
                  <div><div className="metric-label">Engagement</div><div className="metric-value">38.4K</div></div>
                </div>
                <div className="mt-4"><div className="metric-label">Risk score</div><div className="mt-1 flex items-center gap-3"><div className="h-2 flex-1 rounded-full bg-slate-200"><div className="h-2 rounded-full bg-rose-500" style={{ width: '86%' }} /></div><strong className="text-rose-600">86/100</strong></div></div>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white p-6 text-sm font-semibold text-slate-700">
                {['Reddit', 'YouTube', 'X', 'News'].map((platform, index) => <div key={platform} className="flex items-center gap-2"><span className={`flex h-12 w-12 items-center justify-center rounded-full border-2 ${index === 3 ? 'border-rose-400 bg-rose-50 text-rose-700' : 'border-blue-200 bg-blue-50 text-blue-700'}`}>{platform}</span>{index < 3 && <span className="text-blue-500">→</span>}</div>)}
              </div>
            </div>
          </section>

          <section className="mb-6 grid gap-6 xl:grid-cols-[0.95fr_1.05fr]">
            <div className="panel p-4 md:p-5">
              <div className="mb-5 flex items-center justify-between">
                <div>
                  <h2 className="text-xl font-semibold text-white">AI Media Risk Analysis</h2>
                  <p className="mt-1 text-sm text-slate-400">Multimodal integrity signals for analyzed uploads.</p>
                </div>
                <span className="rounded-full border border-rose-400/30 bg-rose-500/10 px-3 py-1 text-xs uppercase tracking-[0.16em] text-rose-300">{analysis.mediaType}</span>
              </div>
              <div className="rounded-xl border border-slate-700 bg-slate-900/70 p-4">
                <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
                  <RiskGauge score={analysis.risk} label="Media risk" />
                  <div>
                    <div className="text-sm text-slate-400">{analysis.asset}</div>
                    <h3 className="mt-1 text-lg font-semibold text-rose-300">{analysis.verdict}</h3>
                    <div className="mt-3 h-2 w-full min-w-52 overflow-hidden rounded-full bg-slate-800">
                      <div className="h-full rounded-full bg-gradient-to-r from-emerald-400 via-amber-400 to-rose-400" style={{ width: `${analysis.risk}%` }} />
                    </div>
                  </div>
                </div>
                <div className="mt-5 grid gap-3 sm:grid-cols-2">
                  {[
                    ['Deepfake probability', `${analysis.deepfake}%`],
                    ['Manipulation probability', `${analysis.manipulation}%`],
                    ['Authenticity score', `${analysis.authenticity}%`],
                    ['Metadata anomalies', analysis.metadata],
                    ['Source reliability', analysis.source],
                    ['Suspicious frames', `${analysis.suspiciousFrames}%`],
                    ['Face manipulation', `${analysis.faceManipulation}%`],
                    ['A/V sync risk', `${analysis.syncRisk}%`],
                  ].map(([label, value]) => (
                    <div key={label} className="rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2">
                      <div className="text-xs text-slate-500">{label}</div>
                      <div className={`mt-1 text-sm font-medium ${label.includes('probability') || label.includes('risk') || label.includes('frames') || label.includes('manipulation') ? riskTone(Number.parseInt(value, 10)) : 'text-slate-100'}`}>{value}</div>
                    </div>
                  ))}
                </div>
                <div className="mt-4 space-y-2 border-t border-slate-800 pt-4 text-xs text-slate-400">
                  <div><span className="text-slate-200">Visual:</span> {analysis.visual}</div>
                  <div><span className="text-slate-200">Audio:</span> {analysis.audio}</div>
                </div>
              </div>
            </div>

            <div className="panel p-4 md:p-5">
              <div className="mb-4 flex items-center justify-between">
                <div>
                  <h2 className="text-lg font-semibold text-white">Rumour propagation</h2>
                  <p className="mt-1 text-sm text-slate-400">Spread velocity and platform matching over the last 5 hours.</p>
                </div>
                <span className="text-xs uppercase tracking-[0.16em] text-cyan-300">Cross-platform</span>
              </div>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={spreadTimeline}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                    <XAxis dataKey="time" stroke="#94a3b8" />
                    <YAxis stroke="#94a3b8" />
                    <Tooltip contentStyle={{ backgroundColor: '#020817', border: '1px solid #334155', borderRadius: '0.75rem' }} />
                    <Line type="monotone" dataKey="mentions" stroke="#22d3ee" strokeWidth={3} dot={{ r: 3 }} />
                    <Line type="monotone" dataKey="platforms" stroke="#a78bfa" strokeWidth={2} dot={{ r: 3 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-400">
                <span><span className="mr-2 inline-block h-2 w-2 rounded-full bg-cyan-400" />Mentions</span>
                <span><span className="mr-2 inline-block h-2 w-2 rounded-full bg-violet-400" />Platforms matching</span>
              </div>
              <div className="mt-6 h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={platformRisk}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                    <XAxis dataKey="platform" stroke="#94a3b8" />
                    <YAxis stroke="#94a3b8" />
                    <Tooltip contentStyle={{ backgroundColor: '#020817', border: '1px solid #334155', borderRadius: '0.75rem' }} />
                    <Bar dataKey="claims" fill="#fb7185" radius={[5, 5, 0, 0]} />
                    <Bar dataKey="confirmed" fill="#34d399" radius={[5, 5, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </section>

          </div>}
        </div>
        </div>
        </main>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AppContents />
    </QueryClientProvider>
  )
}
