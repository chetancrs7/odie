import dayjs from 'dayjs'

/** Round values for the lines of an axis, at most `count` steps apart, that cover the range. */
export function niceTicks(min: number, max: number, count = 4): number[] {
  const range = Math.max(max - min, 0.02)
  const power = 10 ** Math.floor(Math.log10(range / count))
  const step = [1, 2, 5, 10].map((n) => n * power).find((s) => range / s <= count) ?? range
  const first = Math.floor(min / step + 1e-9)
  const last = Math.max(Math.ceil(max / step - 1e-9), first + 1)
  return Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toFixed(6)))
}

/** Move labels apart that would overlap. Returns new positions in the same order. */
export function spreadLabels(positions: number[], gap: number): number[] {
  const order = positions.map((y, index) => ({ y, index })).sort((a, b) => a.y - b.y)
  const placed = order.map(({ y }) => y)
  for (let i = 1; i < placed.length; i++) {
    placed[i] = Math.max(placed[i] ?? 0, (placed[i - 1] ?? 0) + gap)
  }
  // Back up by half of what the group has grown, so that it stays centered.
  const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / (values.length || 1)
  const shift = mean(placed) - mean(positions)
  const result = [...positions]
  order.forEach(({ index }, i) => {
    result[index] = (placed[i] ?? 0) - shift
  })
  return result
}

const HOUR_STEPS = [1, 2, 3, 6, 12, 24, 48, 96, 168]
const MIN_TICK_WIDTH = 100

/** Round hours between two times, such as 06:00 and 18:00, as many as fit into the width */
export function timeTicks(start: number, end: number, width: number): number[] {
  const hours = (end - start) / 3_600_000
  if (hours <= 0) return []
  const step = HOUR_STEPS.find((size) => (size / hours) * width >= MIN_TICK_WIDTH)
  if (!step) return []
  const midnight = dayjs(start).startOf('day')
  const count = Math.ceil((hours + 24) / step)
  return Array.from({ length: count + 1 }, (_, index) =>
    midnight.add(index * step, 'hour').valueOf(),
  ).filter((at) => at > start && at < end)
}
