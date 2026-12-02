import { useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { GuessMap } from '../../common/googleMapUtil/GuessMap'
import { photoUrl, uploadLocation } from './api'
import './CustomMap.css'

export function UploadLocationPage() {
  const token = sessionStorage.getItem('token')
  return token ? <UploadForm token={token} /> : <Navigate to="/authpage" replace />
}

function UploadForm({ token }: { token: string }) {
  const navigate = useNavigate()
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState('')
  const [uploadedImageUrl, setUploadedImageUrl] = useState('')
  const previewRef = useRef('')
  const [position, setPosition] = useState<google.maps.LatLngLiteral | null>(null)
  const [tags, setTags] = useState('')
  const [pending, setPending] = useState(false)
  const [success, setSuccess] = useState('')
  const [error, setError] = useState('')
  const busy = useRef(false)
  const lifetime = useRef<AbortController | null>(null)
  const form = useRef<HTMLFormElement>(null)
  const [mapVersion, setMapVersion] = useState(0)

  useEffect(() => {
    window.scrollTo(0, 0)
    const controller = new AbortController()
    lifetime.current = controller
    return () => { controller.abort(); URL.revokeObjectURL(previewRef.current) }
  }, [])

  function chooseImage(selected: File | null) {
    URL.revokeObjectURL(previewRef.current)
    setError(''); setSuccess(''); setFile(null); setPreview('')
    setUploadedImageUrl('')
    previewRef.current = ''
    if (!selected) return
    if (selected.size > 10 * 1024 * 1024) { setError('Choose an image no larger than 10 MB.'); return }
    if (!/\.(jpe?g|png|webp|gif|bmp)$/i.test(selected.name)) {
      setError('Choose a JPEG, PNG, WebP, GIF or BMP image.'); return
    }
    previewRef.current = URL.createObjectURL(selected)
    setPreview(previewRef.current)
    setFile(selected)
  }

  async function submit() {
    if (busy.current || !file || !position || !tags.trim()) return
    busy.current = true; setPending(true); setError(''); setSuccess('')
    const signal = lifetime.current?.signal
    try {
      const saved = await uploadLocation(token, file, tags, position, signal)
      if (signal?.aborted) return
      setSuccess(`Upload successful! Available to all players under: ${saved.tag.join(', ')}.`)
      // Read the saved photo back from the backend, rather than retaining a local blob preview.
      setUploadedImageUrl(photoUrl(saved.image_url))
      setFile(null); setPosition(null); setTags(''); setPreview('')
      URL.revokeObjectURL(previewRef.current); previewRef.current = ''
      form.current?.reset()
      setMapVersion(value => value + 1)
    } catch (error) {
      if (!signal?.aborted) setError(error instanceof Error ? error.message : 'Unable to upload location.')
    } finally {
      busy.current = false
      if (!signal?.aborted) setPending(false)
    }
  }

  return <main className="custom-map-page custom-map-upload">
    <header className="custom-map-header">
      <button type="button" disabled={pending} onClick={() => navigate('/custommap')}>Back to maps</button>
      <h1>Upload location</h1>
    </header>
    <form ref={form} className="custom-map-upload__form" onSubmit={event => { event.preventDefault(); void submit() }}>
      <div className="custom-map-upload__image">
        <div>
          <label htmlFor="location-image">Upload image</label>
          <input id="location-image" type="file" accept=".jpg,.jpeg,.png,.webp,.gif,.bmp" disabled={pending}
            onChange={event => chooseImage(event.target.files?.[0] ?? null)} />
          <p className="custom-map-muted">JPEG, PNG, WebP, GIF or BMP · up to 10 MB / 16 MP. GIF uses the first frame.</p>
        </div>
        {(uploadedImageUrl || preview) && <img src={uploadedImageUrl || preview}
          alt={uploadedImageUrl ? 'Uploaded location photo' : 'Location image preview'}
          onError={() => {
            if (uploadedImageUrl) setError('The photo was saved, but its preview could not be loaded. You can return to maps to view it.')
          }} />}
      </div>
      <p className="custom-map-upload__hint">Click the map to mark where the photo was taken.</p>
      <div className="custom-map-upload__map">
        <GuessMap key={mapVersion} fill onGuessChange={setPosition} disabled={pending} />
      </div>
      <footer className="custom-map-footer">
        <div className="custom-map-controls">
          <label htmlFor="location-tags">Tags</label>
          <input id="location-tags" value={tags} onChange={event => setTags(event.target.value)}
            placeholder="USA, NY" maxLength={512} disabled={pending} autoComplete="off" required />
          <button type="submit" disabled={pending || !file || !position || !tags.trim()}>
            {pending ? 'Uploading…' : 'Submit'}
          </button>
        </div>
        <p className="custom-map-muted">Separate tags with commas. Tags are case-insensitive and shared by all players.</p>
        {success && <p className="custom-map-success" role="status">{success}</p>}
        {error && <p className="custom-map-error" role="alert">{error}</p>}
      </footer>
    </form>
  </main>
}
