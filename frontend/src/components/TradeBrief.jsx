// TradeBrief.jsx
// props: brief (object | null)
// renders the selected trade brief with all fields + grounding_sources citations

const SIGNAL_COLORS = {
    LONG_SPREAD: 'text-emerald-400',
    SHORT_SPREAD: 'text-red-400',
    NO_TRADE: 'text-slate-500',
    NO_MARKET_LINK: 'text-slate-600',
}

const CONFIDENCE_COLORS = {
    HIGH: 'bg-emerald-950 text-emerald-400 border-emerald-800',
    MEDIUM: 'bg-amber-950 text-amber-400 border-amber-800',
    LOW: 'bg-red-950 text-red-400 border-red-800',
    CONDITIONAL: 'bg-slate-900 text-slate-500 border-slate-700',
}

function MetricPill({ label, value, accent = false }) {
    return (
        <div className="flex flex-col gap-0.5">
            <span className="text-[10px] text-slate-600 uppercase tracking-widest">{label}</span>
            <span className={`text-sm font-mono ${accent ? 'text-emerald-400' : 'text-slate-200'}`}>
                {value}
            </span>
        </div>
    )
}

function SectionLabel({ children }) {
    return (
        <div className="text-[10px] text-slate-600 uppercase tracking-widest mb-1.5">
            {children}
        </div>
    )
}

function ProbBar({ label, value, color }) {
    const pct = Math.round((value ?? 0) * 100)
    return (
        <div className="flex items-center gap-3">
            <span className="text-[11px] text-slate-500 w-28 shrink-0">{label}</span>
            <div className="flex-1 h-1.5 bg-slate-800 rounded-full overflow-hidden">
                <div
                    className={`h-full rounded-full transition-all duration-500 ${color}`}
                    style={{ width: `${pct}%` }}
                />
            </div>
            <span className="text-xs font-mono text-slate-300 w-10 text-right">{pct}%</span>
        </div>
    )
}

export default function TradeBrief({ brief }) {
    if (!brief) {
        return (
            <div className="flex flex-col items-center justify-center flex-1 gap-3 text-slate-700 border-b border-[#1f2833]" style={{ minHeight: 280 }}>
                <span className="text-xs tracking-widest uppercase">select a signal</span>
            </div>
        )
    }

    const signalCls = SIGNAL_COLORS[brief.signal_type] || 'text-slate-400'
    const confCls = CONFIDENCE_COLORS[brief.confidence] || CONFIDENCE_COLORS.CONDITIONAL
    const edgePoly = brief.polymarket_probability - brief.implied_equity_probability
    const edgePct = (edgePoly * 100).toFixed(1)
    const edgeSign = edgePoly >= 0 ? '+' : ''
    const sources = brief.grounding_sources || []

    return (
        <div
            className="border-b border-[#1f2833] overflow-y-auto shrink-0"
            style={{ maxHeight: '60vh' }}
        >
            {/* brief header */}
            <div className="px-5 pt-4 pb-3 border-b border-[#1f2833] flex items-start justify-between gap-4">
                <div>
                    <div className="flex items-center gap-3 mb-1">
                        <span className="text-lg font-bold text-slate-100">
                            {brief.pair?.ticker_a}/{brief.pair?.ticker_b}
                        </span>
                        <span className={`text-sm font-bold ${signalCls}`}>
                            {brief.signal_type?.replace('_', ' ')}
                        </span>
                        {brief.signal_quality === 'HIGH' && (
                            <span className="text-[10px] text-emerald-500 border border-emerald-900 rounded px-1.5 py-0.5">
                                ★ high quality
                            </span>
                        )}
                    </div>
                    <div className="text-xs text-slate-600 font-mono">
                        {brief.signal_id?.slice(0, 16)}…
                    </div>
                </div>
                <div className={`text-xs border rounded px-2 py-1 shrink-0 ${confCls}`}>
                    {brief.confidence}
                </div>
            </div>

            {/* metrics strip */}
            <div className="px-5 py-3 border-b border-[#1f2833] grid grid-cols-5 gap-4">
                <MetricPill label="z-score" value={brief.z_score?.toFixed(3)} accent />
                <MetricPill label="delta (δ)" value={brief.delta?.toFixed(2)} />
                <MetricPill label="direction" value={brief.directional_alignment?.replace('_', ' ')} />
                <MetricPill label="spread action" value={brief.spread_action?.replace('_', ' ')} />
                <MetricPill
                    label="edge"
                    value={`${edgeSign}${edgePct}pp`}
                    accent={Math.abs(edgePoly) > 0.08}
                />
            </div>

            {/* probability bars */}
            <div className="px-5 py-3 border-b border-[#1f2833] flex flex-col gap-2">
                <SectionLabel>probability comparison</SectionLabel>
                <ProbBar
                    label="polymarket implied"
                    value={brief.polymarket_probability}
                    color="bg-violet-500"
                />
                <ProbBar
                    label="equity implied"
                    value={brief.implied_equity_probability}
                    color="bg-emerald-500"
                />
            </div>

            {/* polymarket contract */}
            {brief.polymarket_contract && (
                <div className="px-5 py-3 border-b border-[#1f2833]">
                    <SectionLabel>matched contract</SectionLabel>
                    <div className="text-xs text-slate-300 leading-relaxed">
                        {brief.polymarket_contract.question}
                    </div>
                    <div className="mt-1 text-[11px] text-slate-600 font-mono">
                        id: {brief.polymarket_contract.id?.slice(0, 20)}…
                    </div>
                </div>
            )}

            {/* rationale */}
            {brief.rationale && (
                <div className="px-5 py-3 border-b border-[#1f2833] flex flex-col gap-4">
                    {brief.rationale.thesis && (
                        <div>
                            <SectionLabel>thesis</SectionLabel>
                            <p className="text-xs text-slate-300 leading-relaxed">
                                {brief.rationale.thesis}
                            </p>
                        </div>
                    )}
                    {brief.rationale.risk && (
                        <div>
                            <SectionLabel>tail risk</SectionLabel>
                            <p className="text-xs text-slate-400 leading-relaxed">
                                {brief.rationale.risk}
                            </p>
                        </div>
                    )}
                    {brief.rationale.edge_quantification && (
                        <div>
                            <SectionLabel>edge</SectionLabel>
                            <p className="text-xs text-emerald-500 font-mono">
                                {brief.rationale.edge_quantification}
                            </p>
                        </div>
                    )}
                </div>
            )}

            {/* grounding sources — renders only when gemini search grounding is wired */}
            {sources.length > 0 && (
                <div className="px-5 py-3">
                    <SectionLabel>live sources</SectionLabel>
                    <div className="flex flex-wrap gap-2">
                        {sources.map((src, i) => (
                            <a
                                key={i}
                                href={src.uri}
                                target="_blank"
                                rel="noreferrer"
                                className="
                                    text-[11px] text-slate-400 border border-slate-700 rounded
                                    px-2 py-1 hover:text-emerald-400 hover:border-emerald-800
                                    transition-colors leading-none
                                "
                            >
                                ↗ {(src.title || `source ${i + 1}`).slice(0, 48)}
                            </a>
                        ))}
                    </div>
                </div>
            )}
        </div>
    )
}