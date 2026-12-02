import { useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { getMapTags } from './api'
import type { MapSource, MapTag } from './api'
import './CustomMap.css'

export function CustomMapPage() {
  const token = sessionStorage.getItem('token')
  return token ? <MapCatalog token={token} /> : <Navigate to="/authpage" replace />
}

function MapCatalog({ token }: { token: string }) {
  const navigate = useNavigate()
  const [maps, setMaps] = useState<MapTag[]>([])
  const [pending, setPending] = useState(true)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const busy = useRef(false)

  useEffect(() => {
    window.scrollTo(0, 0)
    const controller = new AbortController()
    getMapTags(token, controller.signal).then(value => {
      if (!controller.signal.aborted) setMaps(value)
    }).catch(error => {
      if (!controller.signal.aborted) setError(error instanceof Error ? error.message : 'Unable to load maps.')
    }).finally(() => {
      if (!controller.signal.aborted) { setPending(false); busy.current = false }
    })
    return () => controller.abort()
  }, [token, refresh])

  function mapGroup(source: MapSource, heading: string, empty: string) {
    const entries = maps.filter(map => map.source === source)
    return <section className="custom-map-catalog__section" aria-label={heading}>
      <h2>{heading}</h2>
      {!entries.length && !pending && <p className="custom-map-muted">{empty}</p>}
      <div className="custom-map-catalog__grid">
        {entries.map(map => <button type="button" className="custom-map-card" key={map.tag}
          onClick={() => navigate(`/custommap/play/${map.source}/${encodeURIComponent(map.tag)}`)}>
          <strong>{map.tag}</strong>
        </button>)}
      </div>
    </section>
  }

  return <main className="custom-map-page custom-map-catalog">
    <header className="custom-map-header">
      <button type="button" onClick={() => navigate('/homepage')}>Back</button>
      <h1>Custom maps</h1>
      <button type="button" disabled={pending} onClick={() => {
        if (busy.current) return
        busy.current = true
        setPending(true); setError(''); setRefresh(value => value + 1)
      }}>Refresh</button>
    </header>
    <div className="custom-map-catalog__content">
      {pending && <p role="status">Loading maps…</p>}
      {error && <p className="custom-map-error" role="alert">{error}</p>}
      {mapGroup('upload', 'Custom map', 'No custom maps yet. Upload a location to create the first one.')}
      {mapGroup('streetview', 'Location by area', 'No areas available.')}
    </div>
    <footer className="custom-map-footer">
      <button className="primary-button" type="button" onClick={() => navigate('/custommap/upload')}>Upload location</button>
    </footer>
  </main>
}
