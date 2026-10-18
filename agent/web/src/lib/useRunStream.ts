import { useEffect, useState } from 'react'
import { EVENT_TYPES, type RunEvent } from './api'

/**
 * Subscribes to a run's server-sent events. The server replays everything from the start, so
 * opening a finished run (or reloading mid-run) rebuilds the same activity feed.
 */
export function useRunStream(runId: string): RunEvent[] {
  const [events, setEvents] = useState<RunEvent[]>([])

  useEffect(() => {
    setEvents([])
    const source = new EventSource(`/api/runs/${runId}/events`)
    const onEvent = (message: MessageEvent<string>) => {
      const event = JSON.parse(message.data) as RunEvent
      setEvents((current) =>
        current.length && current[current.length - 1].id >= event.id ? current : [...current, event],
      )
      if (event.type === 'end') source.close()
    }
    for (const type of EVENT_TYPES) source.addEventListener(type, onEvent as EventListener)
    return () => source.close()
  }, [runId])

  return events
}
