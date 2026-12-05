import { useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { GuessMap } from '../../common/googleMapUtil/GuessMap'
import { GameCanvas } from '../singlePlayer/GameCanvas'
import { photoUrl, startMap, submitMapGuess } from './api'
import type { MapQuestion, MapSource } from './api'
import '../../common/gameLayout.css'
import './CustomMap.css'

export function CustomMapGamePage() {
  const token = sessionStorage.getItem('token')
  const { source, tag } = useParams()
  if (!token) return <Navigate to="/authpage" replace />
  if (!tag || (source !== 'upload' && source !== 'streetview')) return <Navigate to="/custommap" replace />
  return <MapGame key={`${source}:${tag}`} token={token} source={source} tag={tag} />
}

function MapGame({ token, source, tag }: { token: string; source: MapSource; tag: string }) {
  const navigate = useNavigate()
  const [question, setQuestion] = useState<MapQuestion | null>(null)
  const [guess, setGuess] = useState<google.maps.LatLngLiteral | null>(null)
  const [pending, setPending] = useState(true)
  const [error, setError] = useState('')
  const busy = useRef(false)
  const lifetime = useRef<AbortController | null>(null)

  useEffect(() => {
    window.scrollTo(0, 0)
    const controller = new AbortController()
    lifetime.current = controller
    startMap(token, source, tag, undefined, controller.signal).then(value => {
      if (!controller.signal.aborted) { setQuestion(value); setGuess(value.result?.guess ?? null) }
    }).catch(error => {
      if (!controller.signal.aborted) setError(error instanceof Error ? error.message : 'Unable to load location.')
    }).finally(() => { if (!controller.signal.aborted) setPending(false) })
    return () => controller.abort()
  }, [token, source, tag])

  async function act() {
    if (busy.current || pending || (question && !question.result && !guess)) return
    busy.current = true; setPending(true); setError('')
    const signal = lifetime.current?.signal
    try {
      if (!question || question.result) {
        const value = await startMap(token, source, tag, question?.round_id, signal)
        if (!signal?.aborted) { setQuestion(value); setGuess(value.result?.guess ?? null) }
      } else {
        const result = await submitMapGuess(token, question.round_id, guess!, signal)
        if (!signal?.aborted) setQuestion({ ...question, result })
      }
    } catch (error) {
      if (!signal?.aborted) setError(error instanceof Error ? error.message : 'Request failed. Please try again.')
    } finally {
      busy.current = false
      if (!signal?.aborted) setPending(false)
    }
  }

  const result = question?.result
  return <main className="custom-map-page custom-map-game">
    <header className="game-hud custom-map-game__header">
      <span className="game-hud__round">{question?.tag ?? tag}</span>
      <h1>{source === 'upload' ? 'Find this photo' : 'Find this location'}</h1>
      <span className="game-hud__score">Score: {(result?.score ?? 0).toLocaleString()} pts</span>
    </header>
    {question?.image_url ? <div className="custom-map-game__photo-area" key={question.round_id}>
      <LocationPhoto url={photoUrl(question.image_url)} />
      <div className="custom-map-game__guess-map">
        <GuessMap onGuessChange={setGuess} initialGuess={result?.guess} disabled={pending || !!result} />
      </div>
    </div> : question?.pano_id ? <GameCanvas key={question.round_id} panoId={question.pano_id}
      onGuessChange={setGuess} initialGuess={result?.guess} disabled={pending || !!result} />
      : <div className="custom-map-game__loading" role="status">{pending ? 'Loading location…' : 'Unable to load location.'}</div>}
    <footer className="custom-map-footer game-footer">
      <form className="game-controls" onSubmit={event => { event.preventDefault(); void act() }}>
        <button type="submit" disabled={pending || (!!question && !result && !guess)}>
          {pending ? 'Please wait…' : !question ? 'Retry' : result ? 'Next location' : 'Submit guess'}
        </button>
        <label htmlFor="custom-map-result">Result</label>
        <input id="custom-map-result" readOnly placeholder="Submit a guess to see your score"
          value={result ? `${result.score.toLocaleString()} pts · ${result.distance_km.toFixed(3)} km` : ''} />
        <button className="game-exit" type="button" onClick={() => navigate('/custommap')}>Exit game</button>
      </form>
      {error && <p className="custom-map-error" role="alert">{error}</p>}
    </footer>
  </main>
}

function LocationPhoto({ url }: { url: string }) {
  const [failed, setFailed] = useState(false)
  return failed ? <div className="custom-map-game__image-error" role="alert">
    <p>Unable to load this photo.</p>
    <button type="button" onClick={() => setFailed(false)}>Reload photo</button>
  </div> : <img className="custom-map-game__photo" src={url} alt="Find the location shown in this photo"
    onError={() => setFailed(true)} />
}
