import { useEffect, useRef } from 'react'
import { echarts, type ChartOption } from './echarts'

const FOCUS_Y_PX = 60

interface EChartProps {
  option: ChartOption
  className?: string
  height?: number
  group?: string
  focusTime?: number | null
  onAxisTime?: (time_s: number | null) => void
}

export function EChart({
  option,
  className,
  height,
  group,
  focusTime = null,
  onAxisTime,
}: EChartProps) {
  const container = useRef<HTMLDivElement>(null)
  const chart = useRef<echarts.ECharts | null>(null)
  const axisTimeListener = useRef(onAxisTime)

  useEffect(() => {
    axisTimeListener.current = onAxisTime
  }, [onAxisTime])

  useEffect(() => {
    const element = container.current
    if (element === null) {
      return
    }
    const instance = echarts.init(element)
    chart.current = instance
    if (group !== undefined) {
      instance.group = group
      echarts.connect(group)
    }
    instance.on('updateAxisPointer', (event: unknown) => {
      axisTimeListener.current?.(pointerTime(event))
    })
    instance.on('globalout', () => {
      axisTimeListener.current?.(null)
    })
    const observer = new ResizeObserver(() => {
      instance.resize()
    })
    observer.observe(element)
    void document.fonts.ready.then(() => {
      if (!instance.isDisposed()) {
        instance.resize()
      }
    })
    return () => {
      observer.disconnect()
      instance.dispose()
      chart.current = null
    }
  }, [group])

  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true })
  }, [option])

  useEffect(() => {
    const instance = chart.current
    if (instance === null) {
      return
    }
    if (focusTime === null) {
      instance.dispatchAction({ type: 'hideTip' })
      return
    }
    const x: unknown = instance.convertToPixel({ xAxisIndex: 0 }, focusTime)
    if (typeof x === 'number') {
      instance.dispatchAction({ type: 'showTip', x, y: FOCUS_Y_PX })
    }
  }, [focusTime])

  return (
    <div
      ref={container}
      className={className}
      style={height === undefined ? undefined : { height }}
    />
  )
}

function pointerTime(event: unknown): number | null {
  if (typeof event !== 'object' || event === null || !('axesInfo' in event)) {
    return null
  }
  const axes: unknown = event.axesInfo
  const first: unknown = Array.isArray(axes) ? axes[0] : undefined
  if (typeof first === 'object' && first !== null && 'value' in first) {
    return Number(first.value)
  }
  return null
}
