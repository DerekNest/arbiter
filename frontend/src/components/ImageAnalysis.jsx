// ImageAnalysis.jsx — gemini vision multimodal input
import { useState, useRef } from 'react'

const SENTIMENT_COLORS = {
    bullish: 'text-emerald-400',
    bearish: 'text-red-400',
    neutral: 'text-slate-400',
}

export default function ImageAnalysis() {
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
            const r = await fetch('http://localhost:8000/analyze-image', { method: 'POST', body: form })
            const data = await r.json()
            setResult(data)
        } catch {
            setResult({ error: 'request failed', summary: 'could not reach server' })
        }
        setLoading(false)
    }

    const onDrop = (e) => {
        e.preventDefault(); setDragging(false)
        const file = e.dataTransfer.files[0]
        if (file) analyze(file)
    }

    return (
        <div className="border-t border-[#1f2833]">
            <div className="px-4 py-2 border-b border-[#1f2833] flex items-center gap-2">
                <span className="text-[10px] text-slate-500 uppercase tracking-widest">
                    gemini vision · drop a chart or headline
                </span>
            </div>
            <div
                className={`mx-4 my-2 border border-dashed rounded p-3 text-center cursor-pointer transition-colors
                    ${dragging ? 'border-violet-500 bg-violet-950/20' : 'border-slate-700 hover:border-slate-500'}`}
                onDragOver={e => { e.preventDefault(); setDragging(true) }}
                onDragLeave={() => setDragging(false)}
                onDrop={onDrop}
                onClick={() => inputRef.current?.click()}
            >
                <input
                    ref={inputRef} type="file" accept="image/*" className="hidden"
                    onChange={e => { if (e.target.files[0]) analyze(e.target.files[0]) }}
                />
                {loading
                    ? <span className="text-xs text-slate-500 animate-pulse">analyzing with gemini…</span>
                    : <span className="text-xs text-slate-600">drop image or click to upload</span>
                }
            </div>

            {result && !result.error && (
                <div className="px-4 pb-3 flex flex-col gap-1.5">
                    <p className="text-sm text-slate-200 leading-snug">{result.summary}</p>
                    <div className="flex items-center gap-3 flex-wrap">
                        <span className={`text-xs font-bold ${SENTIMENT_COLORS[result.sentiment] || 'text-slate-400'}`}>
                            {result.sentiment}
                        </span>
                        <span className="text-[11px] text-slate-500">{result.catalyst}</span>
                        <span className="text-[11px] text-slate-600 font-mono">δ={result.suggested_delta}</span>
                        <span className="text-[10px] text-slate-700">{result.confidence}</span>
                    </div>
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