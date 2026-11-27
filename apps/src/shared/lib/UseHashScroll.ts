import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router-dom'

/**
 * Deep links such as /report#report-noise on a page whose sections appear only once their data has loaded: after
 * each render, scroll to the hash's element as soon as it exists, once per hash.
 */
export function useHashScroll() {
  const { hash } = useLocation()
  const done = useRef<string | null>(null)
  useEffect(() => {
    if (!hash || done.current === hash) return
    const target = document.getElementById(decodeURIComponent(hash.slice(1)))
    if (!target) return
    done.current = hash
    target.scrollIntoView({ block: 'start' })
  })
}
