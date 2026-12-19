import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { init, use, type EChartsCoreOption } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { ChartNoAxesColumn, Table2 } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Panel } from './ui'

use([BarChart, LineChart, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer])

export const INK = { text: '#16201f', soft: '#66716d', grid: '#e8ece7', axis: '#c5cdc6' }
export const SERIES = { teal: '#00897b', neutral: '#c3ccc6', attention: '#c2570c' }

/** Base commune : axes discrets, infobulle claire, aucune animation longue. */
export const baseOption: EChartsCoreOption = {
  textStyle: { fontFamily: "'Geist Variable', sans-serif", color: INK.soft, fontSize: 11 },
  animationDuration: 300,
  grid: { left: 4, right: 12, top: 34, bottom: 2, containLabel: true },
  legend: { icon: 'roundRect', left: 0, top: 0, itemWidth: 12, itemHeight: 8, itemGap: 16, textStyle: { color: '#47534f', fontSize: 12 } },
}
export const tooltip = {
  trigger: 'axis', backgroundColor: '#fff', borderColor: '#dfe4de', borderWidth: 1, padding: [8, 10],
  textStyle: { color: INK.text, fontSize: 12 }, axisPointer: { type: 'line', lineStyle: { color: INK.axis } },
}
export const xAxis = {
  type: 'category', axisTick: { show: false }, axisLine: { lineStyle: { color: INK.axis } },
  axisLabel: { color: INK.soft, hideOverlap: true },
}
export const yAxis = {
  type: 'value', splitNumber: 4, splitLine: { lineStyle: { color: INK.grid } }, axisLabel: { color: INK.soft },
}

function Canvas({ option, label, height }: { option: EChartsCoreOption; label: string; height: number }) {
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<ReturnType<typeof init> | null>(null)
  useEffect(() => {
    const instance = init(box.current!)
    chart.current = instance
    const observer = new ResizeObserver(() => instance.resize())
    observer.observe(box.current!)
    return () => { observer.disconnect(); instance.dispose(); chart.current = null }
  }, [])
  useEffect(() => { chart.current?.setOption(option, { notMerge: true }) }, [option])
  return <div ref={box} role="img" aria-label={label} style={{ height }} />
}

/** Graphique accompagné de ses données en tableau, accessibles au clavier et au lecteur d'écran. */
export function ChartPanel({ title, note, option, columns, rows, height = 220, summary, className }: {
  title: string; note?: ReactNode; option: EChartsCoreOption; columns: string[]; rows: (string | number)[][]
  height?: number; summary: string; className?: string
}) {
  const [table, setTable] = useState(false)
  const Icon = table ? ChartNoAxesColumn : Table2
  return (
    <Panel title={title} note={note} className={className} action={
      <button onClick={() => setTable(!table)} aria-pressed={table}
        title={table ? 'Afficher le graphique' : 'Afficher les données'}
        aria-label={table ? 'Afficher le graphique' : 'Afficher les données'}
        className="grid size-7 shrink-0 place-items-center rounded-md text-ink-3 hover:bg-sunken hover:text-ink">
        <Icon size={15} aria-hidden="true" />
      </button>}>
      <div className="px-4 pb-4">
        {table ? (
          <div className="overflow-auto" style={{ height }} tabIndex={0}>
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-surface text-left text-ink-3">
                <tr>{columns.map((c, i) => <th key={c} className={`py-1.5 pr-3 font-medium ${i ? 'text-right' : ''}`}>{c}</th>)}</tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={String(r[0])} className="border-t border-line">
                    {r.map((v, i) => <td key={i} className={`py-1.5 pr-3 ${i ? 'text-right' : ''}`}>{v}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Canvas option={option} label={summary} height={height} />}
      </div>
    </Panel>
  )
}
