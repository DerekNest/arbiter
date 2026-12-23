import { useState, useEffect, useRef } from 'react'

// ── SSE connection to FastAPI backend ────────────────────────────
const SSE_URL = '/briefs'
const MAX_BRIEFS = 50

// ── Utility helpers ──────────────────────────────────────────────
const fmt = (n, d = 2) => typeof n === 'number' ? n.toFixed(d) : '—'
const pct = (n) => typeof n === 'number' ? `${(n * 100).toFixed(1)}%` : '—'
const bps = (a, b) => typeof a === 'number' && typeof b === 'number'
    ? `${Math.abs((a - b) * 100).toFixed(1)}pp`
    : '—'

const CONFIDENCE_COLOR = {
    HIGH: 'text-emerald-400 border-emerald-400',
    MEDIUM: 'text-amber-400 border-amber-400',
    LOW: 'text-red-400 border-red-400',
}

const SIGNAL_COLOR = {
    LONG_SPREAD: 'bg-emerald-900/40 text-emerald-300',
    SHORT_SPREAD: 'bg-sky-900/40 text-sky-300',
    NO_TRADE: 'bg-slate-700/40 text-slate-400',
    NO_MARKET_LINK: 'bg-slate-800/40 text-slate-500',
}

function timeAgo(ts) {
    if (!ts) return ''
    const d = Math.floor((Date.now() - new Date(ts)) / 1000)
    if (d < 60) return `${d}s ago`
    if (d < 3600) return `${Math.floor(d / 60)}m ago`
    return `${Math.floor(d / 3600)}h ago`
}

// ── Signal Feed (left panel top) ─────────────────────────────────
function SignalFeed({ briefs, selected, onSelect }) {
    return (
        <div className="flex flex-col h-full">
            <div className="px-4 py-2 border-b border-[#1f2833] text-xs text-slate-500 tracking-widest uppercase">
                signal feed · {briefs.length} briefs
            </div>
            <div className="flex-1 overflow-y-auto">
                {briefs.length === 0 && (
                    <div className="px-4 py-8 text-xs text-slate-600 text-center">
                        awaiting signals...
                    </div>
                )}
                {briefs.map((b) => (
                    <div
                        key={b.signal_id}
                        onClick={() => onSelect(b)}
                        className={`px-4 py-3 border-b border-[#1f2833] cursor-pointer hover:bg-[#1a1f2e] transition-colors
              ${selected?.signal_id === b.signal_id ? 'bg-[#1a1f2e] border-l-2 border-l-emerald-500' : ''}`}
                    >
                        <div className="flex items-center justify-between mb-1">
                            <span className="font-bold text-sm text-slate-200">
                                {b.pair?.ticker_a}/{b.pair?.ticker_b}
                            </span>
                            <span className={`text-xs border px-1.5 py-0.5 rounded ${CONFIDENCE_COLOR[b.confidence] || 'text-slate-400 border-slate-600'}`}>
                                {b.confidence}
                            </span>
                        </div>
                        <div className="flex items-center gap-2 text-xs text-slate-500">
                            <span className={`px-1.5 py-0.5 rounded text-xs ${SIGNAL_COLOR[b.signal_type] || ''}`}>
                                {b.signal_type}
                            </span>
                            <span>z={fmt(b.z_score)}</span>
                            <span className="ml-auto">{timeAgo(b.timestamp)}</span>
                        </div>
                        {b.sector && (
                            <div className="text-xs text-slate-600 mt-0.5">{b.sector}</div>
                        )}
                    </div>
                ))}
            </div>
        </div>
    )
}

// ── Pre-Signal Panel (left panel bottom) ─────────────────────────
// architectural inversion: polymarket conviction fires before equity z-score.
// shows contracts priced with high conviction where the spread hasn't moved yet.
function PreSignalPanel() {
    const [presignals, setPresignals] = useState([])
    const [loading, setLoading] = useState(true)
    const [lastUpdated, setLastUpdated] = useState(null)

    const fetchPresignals = () => {
        fetch('/presignals')
            .then(r => r.json())
            .then(data => {
                setPresignals(Array.isArray(data) ? data : [])
                setLastUpdated(new Date().toLocaleTimeString())
                setLoading(false)
            })
            .catch(() => setLoading(false))
    }

    useEffect(() => {
        fetchPresignals()
        const id = setInterval(fetchPresignals, 60000)
        return () => clearInterval(id)
    }, [])

    return (
        <div className="border-t border-[#1f2833] flex flex-col shrink-0">
            <div className="px-4 py-2 border-b border-[#1f2833] flex items-center justify-between">
                <div className="flex items-center gap-2">
                    <span className="w-1.5 h-1.5 rounded-full bg-violet-400 animate-pulse" />
                    <span className="text-[10px] text-slate-500 uppercase tracking-widest">
                        pre-signal · poly leads equity
                    </span>
                </div>
                {lastUpdated && (
                    <span className="text-[9px] text-slate-700 font-mono">{lastUpdated}</span>
                )}
            </div>

            {loading && (
                <div className="px-4 py-2 text-xs text-slate-700 animate-pulse">scanning…</div>
            )}
            {!loading && presignals.length === 0 && (
                <div className="px-4 py-2 text-xs text-slate-700">no pre-signals active</div>
            )}

            <div className="overflow-y-auto" style={{ maxHeight: 220 }}>
                {presignals.map((ps, i) => (
                    <div key={i} className="px-4 py-2.5 border-b border-[#141b24] hover:bg-[#0f1620] transition-colors">
                        <div className="flex items-start justify-between gap-2 mb-0.5">
                            <div className="flex items-center gap-2">
                                <span className="text-xs font-bold text-violet-400 font-mono">{ps.pair}</span>
                                <span className="text-[10px] text-slate-600 capitalize">{ps.sector}</span>
                            </div>
                            <span className="text-[10px] text-slate-600 font-mono shrink-0">est. {ps.estimated_window}</span>
                        </div>
                        <div className="text-[11px] text-slate-400 leading-relaxed mb-1.5 line-clamp-2">
                            {ps.contract_question}
                        </div>
                        <div className="flex items-center gap-3 mb-1.5">
                            <span className="text-[10px] text-slate-600">
                                poly <span className="text-violet-400 font-mono">{Math.round(ps.contract_probability * 100)}%</span>
                            </span>
                            <span className="text-[10px] text-slate-600">
                                z <span className="text-slate-400 font-mono">{ps.current_zscore}</span>
                            </span>
                            <span className="text-[10px] text-slate-600">
                                hl <span className="text-slate-400 font-mono">{ps.half_life}d</span>
                            </span>
                        </div>
                        <div className="flex items-center gap-2">
                            <div className="flex-1 h-1 bg-slate-800 rounded-full overflow-hidden">
                                <div
                                    className="h-full bg-violet-500 rounded-full transition-all duration-700"
                                    style={{ width: `${Math.round(ps.presignal_strength * 100)}%` }}
                                />
                            </div>
                            <span className="text-[10px] font-mono text-slate-600 w-6 text-right">
                                {Math.round(ps.presignal_strength * 100)}
                            </span>
                        </div>
                    </div>
                ))}
            </div>
        </div>
    )
}

// ── Trade Brief (right panel top) ────────────────────────────────
function TradeBrief({ brief }) {
    if (!brief) return (
        <div className="flex-1 flex items-center justify-center text-slate-600 text-sm">
            select a signal to view brief
        </div>
    )

    const edge = brief.polymarket_probability != null && brief.implied_equity_probability != null
        ? ((brief.polymarket_probability - brief.implied_equity_probability) * 100).toFixed(1)
        : null

    return (
        <div className="flex-1 overflow-y-auto p-5 border-b border-[#1f2833]">
            {/* Header */}
            <div className="flex items-start justify-between mb-3">
                <div>
                    <div className="text-lg font-bold text-slate-100">
                        {brief.pair?.ticker_a} / {brief.pair?.ticker_b}
                    </div>
                    <div className="text-xs text-slate-500 mt-0.5">
                        {brief.sector} · hl={fmt(brief.half_life, 1)}d · {brief.signal_quality}
                    </div>
                </div>
                <div className="flex gap-2">
                    <span className={`text-xs border px-2 py-1 rounded ${CONFIDENCE_COLOR[brief.confidence] || ''}`}>
                        {brief.confidence}
                    </span>
                    <span className={`text-xs px-2 py-1 rounded ${SIGNAL_COLOR[brief.signal_type] || ''}`}>
                        {brief.signal_type}
                    </span>
                </div>
            </div>

            {/* TL;DR — plain english one-liner, first thing non-quant judges see */}
            {brief.tldr && (
                <div className="flex items-start gap-2 bg-[#0e1420] border border-[#1f2d40] rounded p-3 mb-4">
                    <span className="text-emerald-500 text-xs mt-0.5 shrink-0">▶</span>
                    <p className="text-sm text-slate-200 leading-snug font-sans">{brief.tldr}</p>
                </div>
            )}

            {/* Probability bars */}
            <div className="grid grid-cols-2 gap-3 mb-4">
                {[
                    { label: 'polymarket', val: brief.polymarket_probability },
                    { label: 'implied equity', val: brief.implied_equity_probability },
                ].map(({ label, val }) => (
                    <div key={label} className="bg-[#111418] rounded p-3">
                        <div className="text-xs text-slate-500 mb-1">{label}</div>
                        <div className="text-xl font-mono font-bold text-slate-100">{pct(val)}</div>
                        <div className="mt-2 h-1.5 bg-[#1f2833] rounded-full overflow-hidden">
                            <div
                                className="h-full bg-emerald-500 rounded-full transition-all"
                                style={{ width: `${(val || 0) * 100}%` }}
                            />
                        </div>
                    </div>
                ))}
            </div>

            {/* Metrics strip */}
            <div className="flex gap-4 text-xs mb-4 bg-[#111418] rounded p-3">
                <div><span className="text-slate-500">z-score </span><span className="text-slate-200 font-mono">{fmt(brief.z_score)}</span></div>
                <div><span className="text-slate-500">delta </span><span className="text-slate-200 font-mono">{fmt(brief.delta)}</span></div>
                <div><span className="text-slate-500">edge </span><span className={`font-mono ${edge > 0 ? 'text-emerald-400' : 'text-red-400'}`}>{edge != null ? `${edge}pp` : '—'}</span></div>
                <div><span className="text-slate-500">action </span><span className="text-slate-200">{brief.spread_action}</span></div>
            </div>

            {/* Polymarket contract */}
            {brief.polymarket_contract?.question && (
                <div className="bg-[#111418] rounded p-3 mb-4">
                    <div className="text-xs text-slate-500 mb-1">matched contract</div>
                    <div className="text-xs text-slate-300">{brief.polymarket_contract.question}</div>
                    <div className="text-xs text-slate-500 mt-1">p={fmt(brief.polymarket_contract.probability)}</div>
                </div>
            )}

            {/* Rationale */}
            {brief.rationale && (
                <div className="space-y-3">
                    {brief.rationale.thesis && (
                        <div>
                            <div className="text-xs text-slate-500 mb-1 tracking-widest uppercase">thesis</div>
                            <div className="text-sm text-slate-300 leading-relaxed">{brief.rationale.thesis}</div>
                        </div>
                    )}
                    {brief.rationale.edge_quantification && (
                        <div>
                            <div className="text-xs text-slate-500 mb-1 tracking-widest uppercase">edge</div>
                            <div className="text-sm text-emerald-400 font-mono">{brief.rationale.edge_quantification}</div>
                        </div>
                    )}
                    {brief.rationale.risk && (
                        <div>
                            <div className="text-xs text-slate-500 mb-1 tracking-widest uppercase">risk</div>
                            <div className="text-sm text-amber-300/80 leading-relaxed">{brief.rationale.risk}</div>
                        </div>
                    )}
                </div>
            )}
        </div>
    )
}

// ── Alpha Scatter (right panel middle) ───────────────────────────
function AlphaScatter({ briefs }) {
    const validBriefs = briefs.filter(
        b => typeof b.polymarket_probability === 'number' && typeof b.implied_equity_probability === 'number'
    )

    return (
        <div className="h-48 p-4 flex flex-col border-b border-[#1f2833]">
            <div className="text-xs text-slate-500 tracking-widest uppercase mb-2">
                disagreement scatter · {validBriefs.length} signals
            </div>
            <div className="flex-1 relative bg-[#111418] rounded overflow-hidden">
                <div className="absolute inset-0 flex items-center justify-center">
                    <div className="w-full h-px bg-[#1f2833]" style={{ transform: 'rotate(-45deg) scaleX(1.4)' }} />
                </div>
                {validBriefs.slice(0, 30).map((b) => {
                    const x = (b.polymarket_probability || 0) * 100
                    const y = (1 - (b.implied_equity_probability || 0)) * 100
                    const color =
                        b.confidence === 'HIGH' ? '#34d399' :
                            b.confidence === 'MEDIUM' ? '#fbbf24' : '#f87171'
                    return (
                        <div
                            key={b.signal_id}
                            title={`${b.pair?.ticker_a}/${b.pair?.ticker_b} poly=${(b.polymarket_probability * 100).toFixed(1)}% imp=${(b.implied_equity_probability * 100).toFixed(1)}%`}
                            className="absolute w-2 h-2 rounded-full opacity-80 hover:opacity-100 hover:scale-150 transition-transform cursor-pointer"
                            style={{ left: `${x}%`, top: `${y}%`, background: color, transform: 'translate(-50%, -50%)' }}
                        />
                    )
                })}
                <div className="absolute bottom-1 left-2 text-slate-600 text-xs">0%</div>
                <div className="absolute bottom-1 right-2 text-slate-600 text-xs">100%</div>
                <div className="absolute top-1 left-1 text-slate-600 text-xs" style={{ writingMode: 'vertical-rl', transform: 'rotate(180deg)' }}>equity implied →</div>
            </div>
        </div>
    )
}

// ── Image Analysis (right panel bottom) ──────────────────────────
// gemini vision: drop a chart, news headline, or earnings slide.
// returns macro sentiment + suggested delta that maps into brief scoring.
const SENTIMENT_COLORS = {
    bullish: 'text-emerald-400 border-emerald-900 bg-emerald-950/30',
    bearish: 'text-red-400 border-red-900 bg-red-950/30',
    neutral: 'text-slate-400 border-slate-700 bg-slate-800/30',
}
const DELTA_LABELS = {
    1.5: { label: 'strong confirm', color: 'text-emerald-400' },
    1.0: { label: 'oblique', color: 'text-amber-400' },
    0.5: { label: 'contradicts', color: 'text-red-400' },
}

function ImageAnalysis() {
    const [result, setResult] = useState(null)
    const [loading, setLoading] = useState(false)
    const [dragging, setDragging] = useState(false)
    const inputRef = useRef()

    const analyze = async (file) => {
        setLoading(true)
        setResult(null)
        const form = new FormData()
        form.append('file', file)
        try {
            const r = await fetch('/analyze-image', { method: 'POST', body: form })
            const data = await r.json()
            setResult(data)
        } catch {
            setResult({ error: true, summary: 'could not reach server' })
        }
        setLoading(false)
    }

    const onDrop = (e) => {
        e.preventDefault()
        setDragging(false)
        const file = e.dataTransfer.files[0]
        if (file && file.type.startsWith('image/')) analyze(file)
    }

    const deltaInfo = result ? DELTA_LABELS[result.suggested_delta] : null
    const sentimentCls = result ? (SENTIMENT_COLORS[result.sentiment] || SENTIMENT_COLORS.neutral) : ''

    return (
        <div className="shrink-0 border-t border-[#1f2833]">
            <div className="px-4 py-2 border-b border-[#1f2833]">
                <span className="text-[10px] text-slate-500 uppercase tracking-widest">
                    gemini vision · chart or headline analysis
                </span>
            </div>

            <div
                className={`mx-4 my-2 border border-dashed rounded p-3 cursor-pointer transition-colors flex items-center justify-center
                    ${dragging ? 'border-violet-500 bg-violet-950/20' : 'border-slate-700 hover:border-slate-500'}`}
                style={{ minHeight: 44 }}
                onDragOver={e => { e.preventDefault(); setDragging(true) }}
                onDragLeave={() => setDragging(false)}
                onDrop={onDrop}
                onClick={() => inputRef.current?.click()}
            >
                <input
                    ref={inputRef}
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={e => { if (e.target.files[0]) analyze(e.target.files[0]) }}
                />
                {loading
                    ? <span className="text-xs text-violet-400 animate-pulse">gemini analyzing…</span>
                    : <span className="text-xs text-slate-600">drop image or click · charts, headlines, earnings slides</span>
                }
            </div>

            {result && !result.error && (
                <div className="px-4 pb-3 flex flex-col gap-1.5">
                    <p className="text-sm text-slate-200 leading-snug font-sans">{result.summary}</p>
                    <div className="flex items-center gap-2 flex-wrap">
                        {result.sentiment && (
                            <span className={`text-[11px] border rounded px-2 py-0.5 font-bold ${sentimentCls}`}>
                                {result.sentiment}
                            </span>
                        )}
                        {deltaInfo && (
                            <span className={`text-[11px] font-mono ${deltaInfo.color}`}>
                                δ={result.suggested_delta} · {deltaInfo.label}
                            </span>
                        )}
                        {result.confidence && (
                            <span className="text-[10px] text-slate-600 uppercase">{result.confidence}</span>
                        )}
                    </div>
                    {result.catalyst && (
                        <p className="text-[11px] text-slate-500 leading-relaxed">{result.catalyst}</p>
                    )}
                    {result.affected_sectors?.length > 0 && (
                        <div className="flex gap-1.5 flex-wrap">
                            {result.affected_sectors.map((s, i) => (
                                <span key={i} className="text-[10px] text-violet-400 border border-violet-900 rounded px-1.5 py-0.5">
                                    {s}
                                </span>
                            ))}
                        </div>
                    )}
                </div>
            )}
            {result?.error && (
                <div className="px-4 pb-3 text-xs text-red-500">{result.summary}</div>
            )}
        </div>
    )
}

// ── App root ─────────────────────────────────────────────────────
export default function App() {
    const [briefs, setBriefs] = useState([])
    const [selected, setSelected] = useState(null)
    const [connected, setConnected] = useState(false)
    const esRef = useRef(null)

    useEffect(() => {
        function connect() {
            const es = new EventSource(SSE_URL)
            esRef.current = es

            es.onopen = () => setConnected(true)

            es.onmessage = (e) => {
                try {
                    const brief = JSON.parse(e.data)
                    // the server replays its history on every reconnect
                    setBriefs(prev => prev.some(b => b.signal_id === brief.signal_id)
                        ? prev
                        : [brief, ...prev].slice(0, MAX_BRIEFS))
                    setSelected(brief)
                } catch (err) {
                    console.error('[SSE] parse error', err)
                }
            }

            es.onerror = () => {
                setConnected(false)
                es.close()
                setTimeout(connect, 3000)
            }
        }

        connect()
        return () => esRef.current?.close()
    }, [])

    return (
        <div className="bg-[#0a0c0f] text-slate-200 font-mono min-h-screen grid grid-cols-[300px_1fr] grid-rows-[48px_1fr]" style={{ height: '100vh' }}>
            {/* Header */}
            <div className="col-span-2 border-b border-[#1f2833] flex items-center gap-4 px-5 bg-[#111418]">
                <span className={`w-2 h-2 rounded-full ${connected ? 'bg-emerald-400 animate-pulse' : 'bg-red-500'}`} />
                <span className="text-emerald-400 font-bold tracking-widest text-sm">ARBITER</span>
                <span className="text-xs text-slate-500 tracking-wider">STAT ARB × PREDICTION MARKET SIGNAL ENGINE</span>
                <div className="ml-auto flex items-center gap-3">
                    <span className="text-[10px] text-violet-400 border border-violet-900 rounded px-2 py-0.5 uppercase tracking-wider">
                        pre-signal active
                    </span>
                    <span className="text-[10px] text-slate-600 border border-slate-800 rounded px-2 py-0.5 uppercase tracking-wider">
                        vision on
                    </span>
                    <span className="text-xs text-slate-600">{connected ? 'live' : 'reconnecting...'}</span>
                </div>
            </div>

            {/* Left column: signal feed + pre-signal panel */}
            <div className="border-r border-[#1f2833] overflow-hidden flex flex-col" style={{ height: 'calc(100vh - 48px)' }}>
                <div className="flex-1 overflow-hidden flex flex-col min-h-0">
                    <SignalFeed briefs={briefs} selected={selected} onSelect={setSelected} />
                </div>
                <PreSignalPanel />
            </div>

            {/* Right column: brief + scatter + vision */}
            <div className="overflow-hidden flex flex-col" style={{ height: 'calc(100vh - 48px)' }}>
                <TradeBrief brief={selected} />
                <AlphaScatter briefs={briefs} />
                <ImageAnalysis />
            </div>
        </div>
    )
}
