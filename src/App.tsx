import { QueryClient, QueryClientProvider, useMutation, useQuery } from '@tanstack/react-query'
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
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

type Kpi = {
  label: string
  value: string
  change: string | null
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
  engagement?: number | null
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
  verification_status?: string
  sentiment?: 'positive' | 'neutral' | 'negative'
}

type SourceStatus = {
  name: string
  status: string
  detail: string
  last_attempted_at?: string | null
  last_success_at?: string | null
  records_fetched?: number
  records_inserted?: number
  records_updated?: number
  records_duplicate?: number
  records_failed?: number
  error_message?: string | null
  verified?: boolean
  collection_mode?: string
  next_scheduled_at?: string | null
}

type SyncHistoryItem = {
  id: number
  source: string
  started_at: string
  completed_at: string
  status: string
  records_collected: number
  records_fetched: number
  records_inserted: number
  records_updated: number
  records_duplicate: number
  records_failed: number
  error_message: string | null
}

type DashboardMetrics = {
  verified_records: number
  unverified_historical_records: number
  new_records_24h: number
  active_sources: number
  configured_sources: number
  failed_sources: number
}

type Geography = {
  region: string
  value: number
}

type TrackedKeyword = {
  id: number
  keyword: string
  category: string | null
  is_active: boolean
  created_at: string
}

type DashboardResponse = {
  mode: string
  banner: string
  status_message: string
  last_updated?: string | null
  record_count?: number
  metrics: DashboardMetrics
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
  detection_id: number
  filename: string
  media_type: 'image' | 'video'
  classification: string
  deepfake_score: number
  confidence: number
  frames_processed: number
  inference_ms: number
  model_id: string
  method: string
  limitations: string
  created_at: string
}

type DetectionHistoryItem = Omit<MediaAnalysis, 'method' | 'limitations' | 'detection_id'> & { id: number }

type ClaimEvidenceResult = {
  claim: string
  evidence: Array<{ title: string; url: string; source: string | null; published_at: string | null }>
  disclaimer: string
}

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

const emptyDashboard: DashboardResponse = {
  mode: 'live',
  banner: 'LIVE MODE — NO DATA',
  status_message: 'Waiting for the first live provider sync.',
  last_updated: null,
  record_count: 0,
  metrics: {
    verified_records: 0,
    unverified_historical_records: 0,
    new_records_24h: 0,
    active_sources: 0,
    configured_sources: 0,
    failed_sources: 0,
  },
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
    case 'Unavailable':
    case 'Rate Limited':
      return 'border-amber-500/40 bg-amber-500/10 text-amber-300'
    case 'Permission Required':
      return 'border-orange-500/40 bg-orange-500/10 text-orange-300'
    case 'Syncing':
      return 'border-blue-500/40 bg-blue-500/10 text-blue-300'
    case 'Not Synced':
    case 'Not Configured':
    case 'Credentials Required':
    default:
      return 'border-slate-500/40 bg-slate-500/10 text-slate-300'
  }
}

const apiBase = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, '') ?? ''

async function fetchDashboard(): Promise<DashboardResponse> {
  const { data } = await axios.get<DashboardResponse>(`${apiBase}/api/dashboard?mode=live`)
  return data
}

function AppContents() {
  const [activeNav, setActiveNav] = useState('Dashboard')
  const [theme, setTheme] = useState<Theme>('light')
  const [feedPaused, setFeedPaused] = useState(false)
  const [platformFilter, setPlatformFilter] = useState('All')
  const [sentimentFilter, setSentimentFilter] = useState<FeedFilter>('all')
  const [feedSearch, setFeedSearch] = useState('')
  const [feedStartDate, setFeedStartDate] = useState('')
  const [feedEndDate, setFeedEndDate] = useState('')
  const [feedPage, setFeedPage] = useState(1)
  const [keywordInput, setKeywordInput] = useState('')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [uploadStatus, setUploadStatus] = useState('Ready for upload')
  const [uploadedAnalysis, setUploadedAnalysis] = useState<MediaAnalysis | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [cameraStream, setCameraStream] = useState<MediaStream | null>(null)
  const [isAnalyzing, setIsAnalyzing] = useState(false)
  const [claimText, setClaimText] = useState('')
  const cameraVideoRef = useRef<HTMLVideoElement | null>(null)
  const inferenceBusyRef = useRef(false)
  const inferMediaRef = useRef<(file: File) => Promise<void>>(async () => {})

  useEffect(() => {
    const root = document.documentElement
    const prefersLight = window.matchMedia('(prefers-color-scheme: light)').matches
    root.dataset.theme = theme === 'system' && prefersLight ? 'light' : theme === 'light' ? 'light' : 'dark'
  }, [theme])

  useEffect(() => () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl)
  }, [previewUrl])

  useEffect(() => {
    if (!cameraStream || !cameraVideoRef.current) return
    const video = cameraVideoRef.current
    video.srcObject = cameraStream
    void video.play().catch(() => {
      setUploadError('The camera preview could not start. Check browser camera permissions.')
    })
    return () => {
      if (video.srcObject === cameraStream) video.srcObject = null
      cameraStream.getTracks().forEach((track) => track.stop())
    }
  }, [cameraStream])

  useEffect(() => {
    if (!cameraStream) return
    let cancelled = false
    const timer = window.setInterval(() => {
      const video = cameraVideoRef.current
      if (!video || video.readyState < 2 || !video.videoWidth || inferenceBusyRef.current) return
      const canvas = document.createElement('canvas')
      canvas.width = video.videoWidth
      canvas.height = video.videoHeight
      const context = canvas.getContext('2d')
      if (!context) return
      context.drawImage(video, 0, 0, canvas.width, canvas.height)
      canvas.toBlob((blob) => {
        if (!blob || cancelled) return
        void inferMediaRef.current(new File([blob], 'webcam-frame.jpg', { type: 'image/jpeg' }))
      }, 'image/jpeg', 0.85)
    }, 5000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [cameraStream])

  const detectionHistoryQuery = useQuery({
    queryKey: ['deepfake-history'],
    queryFn: async () => (await axios.get<{ detections: DetectionHistoryItem[] }>(`${apiBase}/api/deepfake/history`)).data.detections,
    staleTime: 15000,
    refetchInterval: 30000,
  })

  const claimEvidenceQuery = useMutation({
    mutationFn: async (claim: string) => (
      await axios.get<ClaimEvidenceResult>(`${apiBase}/api/claims/search`, { params: { claim } })
    ).data,
  })

  const trackedKeywordsQuery = useQuery({
    queryKey: ['tracked-keywords'],
    queryFn: async () => (
      await axios.get<{ keywords: TrackedKeyword[] }>(`${apiBase}/api/keywords`)
    ).data.keywords,
    staleTime: 15000,
  })

  const syncHistoryQuery = useQuery({
    queryKey: ['sync-history'],
    queryFn: async () => (
      await axios.get<{ history: SyncHistoryItem[] }>(`${apiBase}/api/sync/history?limit=8`)
    ).data.history,
    staleTime: 15000,
    refetchInterval: 30000,
  })

  const addTrackedKeyword = useMutation({
    mutationFn: async (keyword: string) => (
      await axios.post<TrackedKeyword>(`${apiBase}/api/keywords`, { keyword })
    ).data,
    onSuccess: async () => {
      setKeywordInput('')
      await queryClient.invalidateQueries({ queryKey: ['tracked-keywords'] })
    },
  })

  const { data, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ['dashboard', 'live'],
    queryFn: fetchDashboard,
    staleTime: 6000,
    refetchInterval: feedPaused ? false : 30000,
  })

  const dashboard = {
    ...emptyDashboard,
    ...data,
    metrics: data?.metrics ?? emptyDashboard.metrics,
  }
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
      verificationStatus: item.verification_status ?? 'Unverified historical',
    }
  }), [dashboard.feed])

  const filteredStreamRows = streamRows.filter((item) =>
    (platformFilter === 'All' || item.platform === platformFilter)
    && (sentimentFilter === 'all' || item.sentiment === sentimentFilter)
    && (!feedSearch.trim() || `${item.headline} ${item.text ?? ''} ${item.author}`.toLowerCase().includes(feedSearch.trim().toLowerCase()))
    && (!feedStartDate || Boolean(item.timestamp && item.timestamp.slice(0, 10) >= feedStartDate))
    && (!feedEndDate || Boolean(item.timestamp && item.timestamp.slice(0, 10) <= feedEndDate))
  )
  const feedPageSize = 20
  const feedPageCount = Math.max(1, Math.ceil(filteredStreamRows.length / feedPageSize))
  const visibleFeedPage = Math.min(feedPage, feedPageCount)
  const paginatedStreamRows = filteredStreamRows.slice((visibleFeedPage - 1) * feedPageSize, visibleFeedPage * feedPageSize)

  const analyticsRows = streamRows
  const analytics = useMemo(() => {
    const totalMentions = analyticsRows.length
    const engagementRows = analyticsRows.filter((item) => item.engagement !== null)
    const engagement = engagementRows.length
      ? engagementRows.reduce((sum, item) => sum + (item.engagement ?? 0), 0)
      : null
    const positive = analyticsRows.filter((item) => item.sentiment === 'positive').length
    const negative = analyticsRows.filter((item) => item.sentiment === 'negative').length
    const neutral = analyticsRows.filter((item) => item.sentiment === 'neutral').length
    const topics = dashboard.trends.map((trend) => ({
      topic: trend.name,
      mentions: trend.volume,
      engagement: trend.engagement ?? null,
      sentiment: trend.sentiment,
      risk: null,
      velocity: 'Not available',
    }))
    const platformNames = [...new Set(analyticsRows.map((item) => item.platform))]
    const platformData = platformNames.map((platform) => {
      const sourceRows = analyticsRows.filter((item) => item.platform === platform)
      const withEngagement = sourceRows.filter((item) => item.engagement !== null)
      return {
        platform,
        value: sourceRows.length,
        engagement: withEngagement.length
          ? withEngagement.reduce((sum, item) => sum + (item.engagement ?? 0), 0)
          : null,
        positive: sourceRows.filter((item) => item.sentiment === 'positive').length,
        neutral: sourceRows.filter((item) => item.sentiment === 'neutral').length,
        negative: sourceRows.filter((item) => item.sentiment === 'negative').length,
      }
    })
    const platformContribution = platformData.flatMap((item) =>
      item.engagement === null ? [] : [{ name: item.platform, value: item.engagement }]
    )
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
      positive,
      negative,
      neutral,
      topics,
      platformData,
      platformContribution,
      momentumSeries,
      topicMomentum,
      sentimentData: [
        { name: 'Positive', value: positive, color: '#16a34a' },
        { name: 'Neutral', value: neutral, color: '#64748b' },
        { name: 'Negative', value: negative, color: '#dc2626' },
      ],
      engagementTrend: [...engagementByHour.entries()].sort(([a], [b]) => a.localeCompare(b))
        .map(([time, value]) => ({ time, engagement: value })),
    }
  }, [analyticsRows, dashboard.trends])

  function navigateToSection(item: (typeof navigationItems)[number]) {
    setActiveNav(item.label)
    document.getElementById(item.target)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  function handleFile(file: File | undefined) {
    if (!file) return
    const allowed = ['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/quicktime', 'video/x-msvideo']
    if (!allowed.includes(file.type)) {
      setUploadStatus('Unsupported file type. Use JPG, JPEG, PNG, WEBP, MP4, MOV, or AVI.')
      setUploadError('This file type is not supported.')
      return
    }
    cameraStream?.getTracks().forEach((track) => track.stop())
    setCameraStream(null)
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setSelectedFile(file)
    setPreviewUrl(URL.createObjectURL(file))
    setUploadStatus('Uploaded — ready to analyze')
    setUploadError(null)
    setUploadedAnalysis(null)
  }

  const inferMedia = useCallback(async (file: File) => {
    if (inferenceBusyRef.current) return
    inferenceBusyRef.current = true
    setIsAnalyzing(true)
    setUploadError(null)
    setUploadStatus('Loading model and analyzing media…')
    const form = new FormData()
    form.append('file', file)
    try {
      const { data: result } = await axios.post<MediaAnalysis>(`${apiBase}/api/deepfake/analyze`, form)
      setUploadedAnalysis(result)
      setUploadStatus(`Model inference complete in ${result.inference_ms.toLocaleString()} ms`)
      await queryClient.invalidateQueries({ queryKey: ['deepfake-history'] })
    } catch (requestError) {
      const detail = axios.isAxiosError<{ detail?: string }>(requestError)
        ? requestError.response?.data?.detail
        : undefined
      setUploadStatus('Analysis unavailable')
      setUploadError(detail ?? 'Could not reach the local inference API.')
    } finally {
      inferenceBusyRef.current = false
      setIsAnalyzing(false)
    }
  }, [])
  useEffect(() => {
    inferMediaRef.current = inferMedia
  }, [inferMedia])

  async function analyzeMedia() {
    if (!selectedFile || selectedFile.size > 50 * 1024 * 1024) {
      setUploadError('Select a supported file no larger than 50 MB.')
      return
    }
    await inferMedia(selectedFile)
  }

  async function startCamera() {
    setUploadError(null)
    if (!navigator.mediaDevices?.getUserMedia) {
      setUploadError('Camera access is unavailable in this browser or page context.')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' }, audio: false })
      if (previewUrl) URL.revokeObjectURL(previewUrl)
      setPreviewUrl(null)
      setSelectedFile(null)
      setUploadedAnalysis(null)
      setCameraStream(stream)
      setUploadStatus('Camera active — sampling one frame every five seconds')
    } catch {
      setUploadError('Camera permission was denied or no camera is available.')
    }
  }

  function stopCamera() {
    cameraStream?.getTracks().forEach((track) => track.stop())
    setCameraStream(null)
    setUploadStatus('Camera stopped')
  }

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
          {trackedKeywordsQuery.data?.map((item) => <span key={item.id} className="topic-chip">{item.keyword}</span>)}
          {!trackedKeywordsQuery.isLoading && !trackedKeywordsQuery.isError && !trackedKeywordsQuery.data?.length && <span className="topic-empty">No tracked keywords</span>}
          {trackedKeywordsQuery.isError && <span className="topic-empty">Tracked keywords unavailable</span>}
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
                <span className="rounded-full bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950">{dashboard.banner}</span>
              </div>
              <button type="button" title="Reload the dashboard and sync providers that are due." onClick={() => void refetch()} disabled={isFetching} className="button-secondary disabled:opacity-50">
                {isFetching ? 'Refreshing…' : 'Refresh dashboard'}
              </button>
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
              <div className="context-item"><span className="context-icon">▣</span><span>Verified sources:</span><strong>{dashboard.sources.filter((source) => source.verified).map((source) => source.name).join(', ') || 'None'}</strong></div>
            </div>
            <div className="context-item"><span className="context-icon">▤</span><span>Persisted:</span><strong>{(dashboard.record_count ?? analytics.totalMentions).toLocaleString()} · {dashboard.metrics.verified_records.toLocaleString()} live-fetch verified</strong></div>
            <div className="context-item"><span className="context-icon green">◷</span><span>Last successful sync:</span><strong>{dashboard.last_updated ? new Date(dashboard.last_updated).toLocaleString() : 'Not yet synced'}</strong></div>
          </div>
        </section>

        {isLoading && <div className="mb-6 text-slate-300">Loading live provider records...</div>}
        {error && <div className="mb-6 rounded-lg border border-rose-200 bg-rose-50 p-3 text-rose-700">Unable to reach the data API. Check the backend deployment and API URL.</div>}

        <div className="mb-6 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {[
            { label: 'Live-fetch verified', value: dashboard.metrics.verified_records.toLocaleString(), change: 'Seen in a successful fetch' },
            { label: 'Unverified historical', value: dashboard.metrics.unverified_historical_records.toLocaleString(), change: 'Not revalidated upstream' },
            { label: 'New records · 24h', value: dashboard.metrics.new_records_24h.toLocaleString(), change: 'First collected in last 24h' },
            { label: 'Verified sources', value: `${dashboard.metrics.active_sources}/${dashboard.metrics.configured_sources}`, change: `${dashboard.metrics.failed_sources} configured source(s) need attention` },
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
              <span className="text-xs uppercase tracking-[0.18em] text-cyan-300">Provider data</span>
            </div>

            <div className="h-72">
              {analytics.momentumSeries.length ? (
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
              ) : (
                <div className="flex h-full items-center justify-center rounded-md bg-slate-50 p-6 text-center text-sm text-slate-600">
                  No provider timestamps are available for this chart.
                </div>
              )}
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
                    {!analytics.topicMomentum.length && <tr><td colSpan={analytics.platformData.length + 2} className="py-6 text-center text-slate-500">No recurring topic terms in the current record sample.</td></tr>}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          <div id="intelligence" className="panel p-4 md:p-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-white">Source status</h2>
              <span className="text-xs uppercase tracking-[0.18em] text-slate-400">{dashboard.sources.filter((source) => source.verified).length} verified</span>
            </div>
            <div className="space-y-3">
              {dashboard.sources.map((source) => (
                <div key={source.name} className="rounded-xl border border-slate-700 bg-slate-900/70 p-3">
                  <div className="flex items-center justify-between gap-3">
                    <span className="font-medium text-slate-100">{source.name}</span>
                    <span className={`rounded-full border px-2 py-1 text-[10px] uppercase tracking-[0.18em] ${getStatusClass(source.status)}`}>
                      {source.verified ? 'Connected & Verified' : source.status}
                    </span>
                  </div>
                  <p className="mt-2 text-sm text-slate-300">{source.detail}</p>
                  <div className="mt-3 grid gap-x-4 gap-y-1 text-[11px] text-slate-400 sm:grid-cols-2">
                    <span>Last attempt: {source.last_attempted_at ? new Date(source.last_attempted_at).toLocaleString() : 'Not run'}</span>
                    <span>Last success: {source.last_success_at ? new Date(source.last_success_at).toLocaleString() : 'None'}</span>
                    <span>Latest run: {source.last_attempted_at ? `${source.records_fetched ?? 0} fetched · ${source.records_inserted ?? 0} added` : 'Not run'}</span>
                    {source.last_attempted_at && <span>Updated: {source.records_updated ?? 0} · duplicates: {source.records_duplicate ?? 0} · failures: {source.records_failed ?? 0}</span>}
                    <span>Collection: {source.collection_mode ?? 'Request-driven'}</span>
                    {source.next_scheduled_at && <span>Next scheduled: {new Date(source.next_scheduled_at).toLocaleString()}</span>}
                  </div>
                  {source.error_message && <p className="mt-2 break-words text-xs text-rose-400">{source.error_message}</p>}
                </div>
              ))}
            </div>
            <div className="mt-5 border-t border-slate-200 pt-4">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-800">Recent collection history</h3>
                <span className="text-[10px] uppercase tracking-wide text-slate-500">Provider runs</span>
              </div>
              {syncHistoryQuery.isError && <p role="alert" className="text-xs text-rose-500">Collection history could not be loaded.</p>}
              {syncHistoryQuery.data?.length ? (
                <div className="space-y-2">
                  {syncHistoryQuery.data.map((run) => (
                    <div key={run.id} className="rounded-lg border border-slate-200 bg-white p-2.5">
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <strong className="truncate text-slate-700">{run.source}</strong>
                        <span className={run.status === 'Connected' ? 'text-emerald-600' : 'text-amber-600'}>{run.status}</span>
                      </div>
                      <div className="mt-1 text-[10px] text-slate-500">
                        {new Date(run.completed_at).toLocaleString()} · {run.records_fetched} fetched · {run.records_inserted} added · {run.records_duplicate} duplicates · {run.records_failed} failed
                      </div>
                      {run.error_message && <p className="mt-1 break-words text-[10px] text-rose-500">{run.error_message}</p>}
                    </div>
                  ))}
                </div>
              ) : !syncHistoryQuery.isLoading && !syncHistoryQuery.isError ? (
                <p className="text-xs text-slate-500">No completed collection attempts yet.</p>
              ) : null}
            </div>
          </div>
        </div>

        <section id="sentiment" className="panel mb-6 p-4 md:p-5">
          <div className="mb-5 flex items-center justify-between">
            <div>
              <h2 className="text-xl font-semibold text-slate-900">Analysis</h2>
              <p className="mt-1 text-sm text-slate-500">
                Calculated from the latest dashboard sample (up to 200 records); sentiment is a simple keyword heuristic.
              </p>
            </div>
            <span className="text-xs uppercase tracking-[0.16em] text-blue-600">Refreshes every 30s</span>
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
                {analytics.engagementTrend.length ? (
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={analytics.engagementTrend}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="time" stroke="#64748b" interval="preserveStartEnd" tick={{ fontSize: 10 }} tickFormatter={(value: string) => `${value.slice(11)}:00`} />
                    <YAxis stroke="#64748b" />
                    <Tooltip />
                    <Line type="monotone" dataKey="engagement" stroke="#2563eb" strokeWidth={2} dot={{ r: 3 }} />
                  </LineChart>
                </ResponsiveContainer>
                ) : (
                  <div className="flex h-full items-center justify-center rounded-md bg-slate-50 p-6 text-center text-sm text-slate-600">
                    No interaction metrics were returned for timestamped records.
                  </div>
                )}
              </div>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-3">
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
              <p className="mt-1 text-sm text-slate-500">Compare counts, available engagement, and keyword sentiment from the latest dashboard sample (up to 200 records). Missing metrics are not inferred.</p>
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
              {analytics.platformContribution.length ? <div className="grid items-center gap-3 sm:grid-cols-[1fr_1fr]">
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
                <div className="space-y-2 text-xs">{analytics.platformContribution.map((item, index) => <div key={item.name} className="flex items-center justify-between"><span className="flex items-center gap-2 text-slate-600"><span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: ['#111827', '#ff4500', '#dc2626', '#2563eb', '#16a34a', '#7c3aed', '#0891b2', '#be123c'][index % 8] }} />{item.name}</span><strong className="text-slate-800">{analytics.engagement === null ? 'Not reported' : `${Math.round((item.value / Math.max(analytics.engagement, 1)) * 100)}%`}</strong></div>)}</div>
              </div> : <p className="py-12 text-center text-sm text-slate-500">No interaction metrics have been reported by the available sources.</p>}
            </div>
          </div>
          <div className="viz-card mt-5">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <h3 className="viz-title">Records by source</h3>
                <p className="text-xs text-slate-500">Counts in the latest dashboard sample (up to 200 items); no cross-platform propagation is inferred.</p>
              </div>
              <span className="text-xs font-semibold text-blue-600">{analytics.totalMentions} records</span>
            </div>
            <div className="space-y-3">
              {analytics.platformData.map((item) => (
                <div key={item.platform} className="grid items-center gap-3 md:grid-cols-[100px_1fr_72px_72px_72px]">
                  <div className="flex items-center gap-2 text-sm font-semibold text-slate-700"><span className={`platform-icon platform-${item.platform.toLowerCase()}`}>{item.platform === 'YouTube' ? '▶' : item.platform === 'Reddit' ? '●' : item.platform === 'X' ? '𝕏' : 'N'}</span>{item.platform}</div>
                  <div className="h-3 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-blue-500" style={{ width: `${Math.min(100, item.value / Math.max(...analytics.platformData.map((row) => row.value), 1) * 100)}%` }} /></div>
                  <span className="text-xs text-slate-500">{item.value} records</span>
                  <span className="text-xs font-semibold text-blue-600">{item.engagement?.toLocaleString() ?? 'Not reported'} known interactions</span>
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
            <form className="mb-3 flex flex-wrap gap-2" onSubmit={(event) => {
              event.preventDefault()
              const keyword = keywordInput.trim()
              if (keyword) addTrackedKeyword.mutate(keyword)
            }}>
              <input aria-label="Keyword to track" value={keywordInput} onChange={(event) => setKeywordInput(event.target.value)} maxLength={100} className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900" placeholder="Add a keyword to track" />
              <button type="submit" disabled={!keywordInput.trim() || addTrackedKeyword.isPending} className="button-primary disabled:opacity-50">
                {addTrackedKeyword.isPending ? 'Saving…' : 'Track keyword'}
              </button>
            </form>
            {addTrackedKeyword.isError && <p role="alert" className="mb-3 text-sm text-rose-600">Could not save this keyword. It may already be tracked or the API may be unavailable.</p>}
            {trackedKeywordsQuery.isError && <p role="alert" className="mb-3 text-sm text-rose-600">Tracked keywords could not be loaded from the API.</p>}
            {trackedKeywordsQuery.data?.length ? (
              <div className="mb-3 flex flex-wrap gap-2">
                {trackedKeywordsQuery.data.map((item) => <span key={item.id} className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs text-blue-800">{item.keyword}</span>)}
              </div>
            ) : null}
            <p className="mb-4 text-xs text-slate-500">Tracked terms are added to keyword-search providers and sampled on their next successful sync.</p>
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
              <span className="text-xs uppercase tracking-[0.18em] text-cyan-300">Fetched records</span>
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
                  <h2 className="text-xl font-semibold text-white">Social Media Intelligence</h2>
                  <span className={`rounded-full border px-2 py-1 text-[10px] uppercase tracking-[0.18em] ${dashboard.feed.length ? 'border-emerald-400/40 bg-emerald-500/10 text-emerald-300' : 'border-slate-400/40 bg-slate-500/10 text-slate-500'}`}>{dashboard.feed.length ? dashboard.banner : 'No records'}</span>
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
            <div className="mb-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <input aria-label="Search feed" value={feedSearch} onChange={(event) => setFeedSearch(event.target.value)} className="rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900" placeholder="Search post text or author" />
              <label className="flex items-center gap-2 text-xs text-slate-500">From <input aria-label="Feed start date" type="date" value={feedStartDate} onChange={(event) => setFeedStartDate(event.target.value)} className="min-w-0 rounded-lg border border-slate-300 px-2 py-2 text-sm text-slate-900" /></label>
              <label className="flex items-center gap-2 text-xs text-slate-500">To <input aria-label="Feed end date" type="date" value={feedEndDate} onChange={(event) => setFeedEndDate(event.target.value)} className="min-w-0 rounded-lg border border-slate-300 px-2 py-2 text-sm text-slate-900" /></label>
              <div className="flex items-center justify-between gap-2 text-xs text-slate-500">
                <span>{filteredStreamRows.length} matching records</span>
                <div className="flex items-center gap-2">
                  <button type="button" disabled={visibleFeedPage <= 1} onClick={() => setFeedPage((page) => Math.max(1, page - 1))} className="button-secondary disabled:opacity-40">Previous</button>
                  <span>{visibleFeedPage}/{feedPageCount}</span>
                  <button type="button" disabled={visibleFeedPage >= feedPageCount} onClick={() => setFeedPage((page) => Math.min(feedPageCount, page + 1))} className="button-secondary disabled:opacity-40">Next</button>
                </div>
              </div>
            </div>
            <p className="mb-3 text-xs text-slate-500">Feed filters apply to the latest 200 dashboard records. The posts API supports pagination across persisted records.</p>
            <div className="grid gap-3">
              {paginatedStreamRows.map((signal) => (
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
                    <span>Record status: <strong>{signal.verificationStatus}</strong></span>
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
              {!paginatedStreamRows.length && (
                <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
                  {dashboard.feed.length ? 'No records match these filters.' : 'No source records are available yet.'}
                </p>
              )}
            </div>
          </section>

          <div className="space-y-4">
          <section id="risk-analysis" className="panel mb-6 p-4 md:p-5">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-xl font-semibold text-slate-900">Claim analysis</h2>
                <p className="mt-1 text-sm text-slate-500">Search related public news coverage; this does not determine truth.</p>
              </div>
              <span className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs uppercase tracking-wide text-blue-800">GDELT search</span>
            </div>
            <form onSubmit={(event) => {
              event.preventDefault()
              const claim = claimText.trim()
              if (claim.length >= 8) claimEvidenceQuery.mutate(claim)
            }}>
              <label htmlFor="claim-text" className="mb-2 block text-sm font-medium text-slate-700">Claim text</label>
              <textarea id="claim-text" value={claimText} onChange={(event) => setClaimText(event.target.value)} minLength={8} maxLength={500} required rows={3} className="w-full rounded-lg border border-slate-300 p-3 text-sm text-slate-900 outline-none focus:border-blue-500" placeholder="Enter a claim to search related public news coverage." />
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <button type="submit" disabled={claimEvidenceQuery.isPending || claimText.trim().length < 8} className="button-primary disabled:cursor-not-allowed disabled:opacity-50">
                  {claimEvidenceQuery.isPending ? 'Searching…' : 'Search related coverage'}
                </button>
                <span className="text-xs text-slate-500">Results are related reporting, not supporting or contradicting evidence.</span>
              </div>
            </form>
            {claimEvidenceQuery.isError && <p role="alert" className="mt-4 rounded-md bg-rose-50 p-3 text-sm text-rose-700">Could not retrieve public coverage. Check API connectivity and GDELT availability.</p>}
            {claimEvidenceQuery.data && (
              <div className="mt-4 space-y-3">
                <p className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">{claimEvidenceQuery.data.disclaimer}</p>
                {claimEvidenceQuery.data.evidence.length ? claimEvidenceQuery.data.evidence.map((item) => (
                  <article key={item.url} className="rounded-lg border border-slate-200 p-3">
                    <a href={item.url} target="_blank" rel="noreferrer" className="font-medium text-blue-700 hover:underline">{item.title}</a>
                    <div className="mt-1 text-xs text-slate-500">{item.source ?? 'Publisher unavailable'} · {item.published_at ? new Date(item.published_at).toLocaleString() : 'Date unavailable'} · Retrieved via GDELT</div>
                  </article>
                )) : <p className="text-sm text-slate-600">No related coverage was returned for this search.</p>}
              </div>
            )}
          </section>

          <section id="multimodal-lab" className="panel mb-6 p-4 md:p-5">
            <div className="mb-5 flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
              <div>
                <h2 className="text-xl font-semibold text-slate-900">Deepfake Detection</h2>
                <p className="mt-1 text-sm text-slate-500">Runs the configured Apache-2.0 image classifier on the backend; results are model scores, not proof.</p>
              </div>
              <span className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs uppercase tracking-[0.16em] text-blue-700">Local model inference</span>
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
                {cameraStream ? (
                  <video ref={cameraVideoRef} muted playsInline className="max-h-56 w-full rounded-md bg-slate-900 object-contain" />
                ) : selectedFile && previewUrl ? (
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
                {uploadError && <p role="alert" className="mt-3 rounded-md bg-rose-50 p-2 text-sm text-rose-700">{uploadError}</p>}
                <div className="mt-4 grid grid-cols-2 gap-2">
                  <button type="button" disabled={!selectedFile || isAnalyzing || !!cameraStream} onClick={analyzeMedia} className="button-primary disabled:cursor-not-allowed disabled:opacity-40">
                    {isAnalyzing ? 'Analyzing…' : 'Analyze media'}
                  </button>
                  {cameraStream
                    ? <button type="button" onClick={stopCamera} className="button-secondary">Stop camera</button>
                    : <button type="button" disabled={isAnalyzing} onClick={startCamera} className="button-secondary disabled:opacity-40">Start camera</button>}
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-4">
                {uploadedAnalysis ? (
                  <>
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <h3 className="text-lg font-semibold text-slate-900">{uploadedAnalysis.classification}</h3>
                      <span className="text-sm text-slate-600">Deepfake score {uploadedAnalysis.deepfake_score.toFixed(2)}%</span>
                    </div>
                    <div className="mt-3 grid gap-3 sm:grid-cols-2">
                      <div className="rounded-md bg-slate-50 p-3"><div className="metric-label">Model confidence (uncalibrated)</div><div className="metric-value">{uploadedAnalysis.confidence.toFixed(2)}%</div></div>
                      <div className="rounded-md bg-slate-50 p-3"><div className="metric-label">Inference</div><div className="metric-value">{uploadedAnalysis.inference_ms.toLocaleString()} ms · {uploadedAnalysis.frames_processed} {uploadedAnalysis.media_type === 'video' ? 'frames' : 'image'}</div></div>
                    </div>
                    <p className="mt-3 text-xs text-slate-500">Model: {uploadedAnalysis.model_id} · {uploadedAnalysis.method}</p>
                    <p className="mt-3 text-sm text-amber-800">{uploadedAnalysis.limitations}</p>
                  </>
                ) : (
                  <p className="flex min-h-40 items-center justify-center text-center text-sm text-slate-500">
                    No inference result yet. If model dependencies or weights are missing, the API reports an error instead of returning a placeholder score.
                  </p>
                )}
              </div>
            </div>
            <p className="mt-4 text-xs text-slate-500">Image classification is trained for face imagery. Video scores average up to eight sampled frames; temporal motion and audio are not analyzed. Uploaded media is not retained in detection history.</p>
          </section>

          <section className="panel mb-6 p-4 md:p-5">
            <div className="mb-5 flex items-center justify-between">
              <div>
                <h2 className="text-xl font-semibold text-slate-900">Detection history</h2>
                <p className="mt-1 text-sm text-slate-500">Persisted model results; uploaded media itself is not stored.</p>
              </div>
              <button type="button" onClick={() => void detectionHistoryQuery.refetch()} className="button-secondary">Refresh history</button>
            </div>
            {detectionHistoryQuery.isError && <p role="alert" className="text-sm text-rose-700">Could not load detection history from the API.</p>}
            {!detectionHistoryQuery.data?.length ? (
              <p className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">No completed model detections are stored yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full text-left text-sm">
                  <thead className="text-xs uppercase tracking-wide text-slate-500"><tr><th className="p-2">File</th><th className="p-2">Type</th><th className="p-2">Model label</th><th className="p-2">Score</th><th className="p-2">Inference</th><th className="p-2">Time</th></tr></thead>
                  <tbody>{detectionHistoryQuery.data.map((item) => (
                    <tr key={item.id} className="border-t border-slate-100 text-slate-700">
                      <td className="p-2">{item.filename}</td><td className="p-2">{item.media_type}</td><td className="p-2">{item.classification}</td>
                      <td className="p-2">{item.deepfake_score.toFixed(2)}%</td><td className="p-2">{item.inference_ms.toLocaleString()} ms</td>
                      <td className="p-2">{new Date(item.created_at).toLocaleString()}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
          </section>
          </div>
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
