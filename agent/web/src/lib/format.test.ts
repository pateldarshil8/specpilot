import { describe, expect, it } from 'vitest'
import { duration, evidenceUrl, hostOf, pct, usd } from './format'

describe('format', () => {
  it('formats percentages and money, with n/a for unknown values', () => {
    expect(pct(0.857)).toBe('86%')
    expect(pct(null)).toBe('n/a')
    expect(usd(0.0421)).toBe('$0.0421')
    expect(usd(12.3456)).toBe('$12.35')
    expect(usd(undefined)).toBe('n/a')
  })

  it('formats durations', () => {
    const t = '2026-01-01T00:00:00Z'
    expect(duration(t, '2026-01-01T00:00:42Z')).toBe('42s')
    expect(duration(t, '2026-01-01T00:03:05Z')).toBe('3m 5s')
    expect(duration(t, '2026-01-01T02:10:00Z')).toBe('2h 10m')
    expect(duration(null)).toBe('')
  })

  it('shortens URLs and encodes evidence paths', () => {
    expect(hostOf('http://localhost:3000/a')).toBe('localhost:3000')
    expect(hostOf('nonsense')).toBe('nonsense')
    expect(evidenceUrl('r1', 'R1.C1-s1/step 001.jpg')).toBe('/api/runs/r1/files/R1.C1-s1/step%20001.jpg')
  })
})
