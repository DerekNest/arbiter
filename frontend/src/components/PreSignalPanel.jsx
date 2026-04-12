// PreSignalPanel.jsx — polymarket-first pre-signal queue
// the architectural inversion: prediction market moves BEFORE equity z-score fires
import { useState, useEffect } from 'react'

function StrengthBar({ value }) {
    const pct = Math.round(value * 100)
    return (
        <div className="flex items-center gap-2">
            <div className="flex-1 h-1 bg-slate-800 rounded-full overflow-hidden">
                <div
                    className="h-full bg-violet-500 rounded-full transition-all duration-700"
                    style={{ width: `${pct}%` }}
                />
            </div>
            <span className="text-[10px] font-mono text-slate-500 w-6 text-right">{pct}</span>
        </div>
    )
}

export default function PreSignalPanel() {
    const [presignals, setPresignals] = useState([])
    const [loading, setLoading] = useState(true)
    const [lastUpdated, setLastUpdated] = useState(null)

    const fetchPresignals = () => {
        fetch('http://localhost:8000/presignals')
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
        <div className="border-t border-[#1f2833] flex flex-col">
            {/* panel header */}
            <div className="px-4 py-2 border-b border-[#1f2833] flex items-center justify-between">
                <div className="flex items-center gap-2">
                    <span className="w-1.5 h-1.5 rounded-full bg-violet-400 animate-pulse" />
                    <span className="text-[10px] text-slate-500 uppercase tracking-widest">
                        pre-signal queue · poly leads equity
                    </span>
                </div>
                {lastUpdated && (
                    <span className="text-[9px] text-slate-700 font-mono">{lastUpdated}</span>
                )}
            </div>

            {loading && (
                <div className="px-4 py-3 text-xs text-slate-700 animate-pulse">
                    scanning polymarket contracts…
                </div>
            )}

            {!loading && presignals.length === 0 && (
                <div className="px-4 py-3 text-xs text-slate-700">
                    no pre-signals active — all matched pairs already in motion
                </div>
            )}

            <div className="overflow-y-auto" style={{ maxHeight: 240 }}>
                {presignals.map((ps, i) => (
                    <div
                        key={i}
                        className="px-4 py-2.5 border-b border-[#141b24] hover:bg-[#0f1620] transition-colors"
                    >
                        {/* pair + window */}
                        <div className="flex items-start justify-between gap-2 mb-1">
                            <div className="flex items-center gap-2">
                                <span className="text-xs font-bold text-violet-400 font-mono">
                                    {ps.pair}
                                </span>
                                <span className="text-[10px] text-slate-600 capitalize">
                                    {ps.sector}
                                </span>
                            </div>
                            <span className="text-[10px] text-slate-600 font-mono shrink-0">
                                est. {ps.estimated_window}
                            </span>
                        </div>

                        {/* matched contract question */}
                        <div className="text-[11px] text-slate-400 leading-relaxed mb-1.5 line-clamp-2">
                            {ps.contract_question}
                        </div>

                        {/* metrics row */}
                        <div className="flex items-center gap-4 mb-1.5">
                            <span className="text-[10px] text-slate-600">
                                poly{' '}
                                <span className="text-violet-400 font-mono">
                                    {Math.round(ps.contract_probability * 100)}%
                                </span>
                            </span>
                            <span className="text-[10px] text-slate-600">
                                z-score{' '}
                                <span className="text-slate-400 font-mono">
                                    {ps.current_zscore}
                                </span>
                            </span>
                            <span className="text-[10px] text-slate-600">
                                hl{' '}
                                <span className="text-slate-400 font-mono">
                                    {ps.half_life}d
                                </span>
                            </span>
                        </div>

                        {/* strength bar */}
                        <StrengthBar value={ps.presignal_strength} />
                    </div>
                ))}
            </div>
        </div>
    )
}