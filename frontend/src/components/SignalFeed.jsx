// SignalFeed.jsx
// props: briefs (array), selected (brief|null), onSelect (fn)

const CONFIDENCE_COLOR = {
    HIGH: 'text-emerald-400 border-emerald-800',
    MEDIUM: 'text-amber-400 border-amber-800',
    LOW: 'text-red-400 border-red-800',
    CONDITIONAL: 'text-slate-400 border-slate-700',
}

const SIGNAL_BADGE = {
    LONG_SPREAD: { label: 'LONG', cls: 'bg-emerald-950 text-emerald-400' },
    SHORT_SPREAD: { label: 'SHORT', cls: 'bg-red-950 text-red-400' },
    NO_TRADE: { label: 'NO TRADE', cls: 'bg-slate-900 text-slate-500' },
    NO_MARKET_LINK: { label: 'NO LINK', cls: 'bg-slate-900 text-slate-600' },
}

function timeAgo(ts) {
    if (!ts) return ''
    const diff = Math.floor((Date.now() - new Date(ts).getTime()) / 1000)
    if (diff < 60) return `${diff}s ago`
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`
    return `${Math.floor(diff / 3600)}h ago`
}

export default function SignalFeed({ briefs, selected, onSelect }) {
    if (briefs.length === 0) {
        return (
            <div className="flex flex-col items-center justify-center h-full gap-3 text-slate-600">
                <div className="w-2 h-2 rounded-full bg-slate-700 animate-pulse" />
                <span className="text-xs tracking-widest uppercase">awaiting signals</span>
            </div>
        )
    }

    return (
        <div className="flex flex-col h-full overflow-hidden">
            {/* feed header */}
            <div className="px-4 py-2 border-b border-[#1f2833] flex items-center justify-between shrink-0">
                <span className="text-xs text-slate-500 uppercase tracking-widest">signal feed</span>
                <span className="text-xs text-slate-600">{briefs.length} briefs</span>
            </div>

            {/* scrollable list */}
            <div className="overflow-y-auto flex-1 divide-y divide-[#1a1f27]">
                {briefs.map((brief) => {
                    const isSelected = brief.signal_id === selected?.signal_id
                    const badge = SIGNAL_BADGE[brief.signal_type] || SIGNAL_BADGE.NO_TRADE
                    const confCls = CONFIDENCE_COLOR[brief.confidence] || CONFIDENCE_COLOR.CONDITIONAL
                    const quality = brief.signal_quality

                    return (
                        <button
                            key={brief.signal_id}
                            onClick={() => onSelect(brief)}
                            className={`
                                w-full text-left px-4 py-3 transition-colors
                                ${isSelected ? 'bg-[#0f1419] border-l-2 border-emerald-600' : 'hover:bg-[#0d1117] border-l-2 border-transparent'}
                            `}
                        >
                            {/* top row: pair + signal type */}
                            <div className="flex items-center justify-between mb-1.5">
                                <div className="flex items-center gap-2">
                                    <span className="text-sm font-bold text-slate-100">
                                        {brief.pair?.ticker_a}/{brief.pair?.ticker_b}
                                    </span>
                                    {quality === 'HIGH' && (
                                        <span className="text-[10px] text-emerald-500 border border-emerald-900 rounded px-1 py-0.5 leading-none">
                                            ★ HQ
                                        </span>
                                    )}
                                </div>
                                <span className={`text-[10px] px-1.5 py-0.5 rounded font-bold tracking-wider ${badge.cls}`}>
                                    {badge.label}
                                </span>
                            </div>

                            {/* middle row: z-score + confidence */}
                            <div className="flex items-center justify-between mb-1">
                                <span className="text-xs text-slate-500">
                                    z = <span className="text-slate-300">{brief.z_score?.toFixed(3)}</span>
                                    <span className="ml-2 text-slate-600">·</span>
                                    <span className="ml-2 text-slate-500">
                                        δ = <span className="text-slate-300">{brief.delta?.toFixed(2)}</span>
                                    </span>
                                </span>
                                <span className={`text-[10px] border rounded px-1.5 py-0.5 leading-none ${confCls}`}>
                                    {brief.confidence}
                                </span>
                            </div>

                            {/* bottom row: polymarket question truncated + timestamp */}
                            <div className="flex items-end justify-between gap-2">
                                <span className="text-[11px] text-slate-600 truncate leading-tight max-w-[200px]">
                                    {brief.polymarket_contract?.question}
                                </span>
                                <span className="text-[10px] text-slate-700 shrink-0">
                                    {timeAgo(brief.timestamp)}
                                </span>
                            </div>
                        </button>
                    )
                })}
            </div>
        </div>
    )
}