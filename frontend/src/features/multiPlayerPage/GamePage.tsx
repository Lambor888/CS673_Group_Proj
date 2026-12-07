import { useCallback, useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { useLobbySocket } from '../lobbyPage/useLobbySocket'
import { ConnectionBanner } from '../lobbyPage/ConnectionBanner'
import { GameCanvas } from './GameCanvas'
import { Countdown } from '../../common/countdown/Countdown'
import type { CountdownHandle } from '../../common/countdown/Countdown'
import { getMe, getToken } from '../userAuth/api'
import { getLobbyGame, nextLobbyRound, submitLobbyGuess } from './api'
import type { LobbyGame } from './api'
import { leaveLobby } from '../lobbyPage/api'
import './GamePage.css'
import '../../common/gameLayout.css'
import type { LobbySocketMessage } from '../lobbyPage/useLobbySocket'

function hasEnded(game: LobbyGame) {
    return game.over
}

export function GamePage(){
    const { id } = useParams<{id: string}>()
    if (!sessionStorage.getItem('token')) return <Navigate to="/authpage" replace />
    return id ? <LobbyGamePage key={id} id={id} /> : <p role="alert">Missing lobby ID.</p>
}

interface ChatMessage {
    user: string
    text: string
}

function MessageBox({ messages, send, connected }: {
    messages: ChatMessage[]
    send: (msg: LobbySocketMessage) => boolean
    connected: boolean
}) {
    const [text, setText] = useState('')
    const bottomRef = useRef<HTMLDivElement>(null)

    useEffect(() => {
        bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
    }, [messages])

    function handleSubmit(e: React.SubmitEvent<HTMLFormElement>) {
        e.preventDefault()
        const trimmed = text.trim()
        if (!trimmed) return
        if (send({ type: 'chat', text: trimmed })) setText('')
    }

    return (
        <div className="glass-box">
            <div className="glass-messages">
                {messages.map((m, i) => (
                    <p key={i}>{m.user}: {m.text}</p>
                ))}
                <div ref={bottomRef} />
            </div>
            <form onSubmit={handleSubmit} className="glass-form">
                <input
                    className="glass-input"
                    value={text}
                    onChange={e => setText(e.target.value)}
                    placeholder="Type a message"
                    maxLength={200}
                    autoComplete="off"
                />
                <button
                    className="glass-submit"
                    type="submit"
                    aria-label="Send"
                    disabled={!text.trim() || !connected}
                >
                </button>
            </form>
        </div>
    )
}


function LobbyGamePage({ id }: { id: string }) {
    const navigate = useNavigate()
    const [guess, setGuess] = useState<google.maps.LatLngLiteral | null>(null)
    const [game, setGame] = useState<LobbyGame | null>(null)
    const [error, setError] = useState('')
    const [submitError, setSubmitError] = useState('')
    const [userId, setUserId] = useState<number | null>(null)
    const [pending, setPending] = useState(false)
    const [leaving, setLeaving] = useState(false)
    const [leaveError, setLeaveError] = useState('')
    const [messages, setMessages] = useState<ChatMessage[]>([])
    const ended = useRef(false)
    const leavingRef = useRef(false)
    const busy = useRef(false)
    const version = useRef(0)
    const timer = useRef<CountdownHandle>(null)
    useEffect(() => {
        const controller = new AbortController()
        let refresh: ReturnType<typeof setTimeout> | undefined
        let previousRound = ''
        let playerId: number | null = null
        let advancedRound = 0
        let advance: ReturnType<typeof setTimeout> | undefined
        async function load() {
            if (ended.current) return
            const requestVersion = version.current
            try {
                if (playerId === null) {
                    const user = await getMe(getToken())
                    if (controller.signal.aborted) return
                    playerId = user.id
                    setUserId(user.id)
                }
                const value = await getLobbyGame(getToken(), id, controller.signal)
                if (controller.signal.aborted) return
                if (busy.current || ended.current || leavingRef.current || requestVersion !== version.current) return
                const roundKey = `${value.current_round.number}:${value.current_round.pano_id}`
                if (roundKey !== previousRound) setGuess(null)
                previousRound = roundKey
                setGame(value)
                ended.current = hasEnded(value)
                setError('')
                // Follow the server's clock: it decides when the round ends.
                const round = value.current_round
                timer.current?.settimer(round.finished ? 0 : round.seconds_left)
                // Show the round result for 5 s, then start the next round (the server ignores repeats).
                if (round.finished && !value.over && value.active_players.includes(playerId!) && advancedRound !== round.number) {
                    advancedRound = round.number
                    advance = setTimeout(() => {
                        if (controller.signal.aborted || leavingRef.current || ended.current) { advancedRound = 0; return }
                        void nextLobbyRound(getToken(), id, round.number).catch(() => { advancedRound = 0 })
                    }, 5000)
                }
            } catch (err) {
                if (controller.signal.aborted) return
                setError(err instanceof Error ? err.message : 'Unable to load street view.')
            } finally {
                // Always resume polling, including when a stale response is ignored.
                if (!controller.signal.aborted && !ended.current) refresh = setTimeout(() => void load(), 3000)
            }
        }
        void load()
        return () => {
            controller.abort()
            clearTimeout(refresh)
            clearTimeout(advance)
        }
    }, [id])
    // Stay connected to the lobby while playing: the server keeps your seat only while you're
    // connected (or briefly after a drop), and this is where lobby_closed / removal reach you.
    const handleMessage = useCallback((msg: LobbySocketMessage) => {
        if (msg.type === 'chat'){
            const chat = { user: String(msg.user), text: String(msg.text) }
            setMessages(prevMessages => [...prevMessages, chat].slice(-200))
        }
    }, [id])
    const { status, send, stop } = useLobbySocket(id, handleMessage)

    const gameEnded = game !== null && hasEnded(game)
    const submitted = userId !== null && !!game?.current_round.submitted.includes(userId)
    const disabled = pending || leaving || gameEnded || !game || userId === null || submitted || game.current_round.finished
        || game.over || !game.active_players.includes(userId)
    const result = userId === null ? null : game?.current_round.results?.[userId]
    const resultText = result
        ? `${result.guessed ? `${result.distance_km?.toFixed(3)} km` : 'No guess'} · -${result.penalty ?? 0} HP · ${game?.points[userId!] ?? 0} HP left`
        : submitted ? 'Submitted. Waiting for other players…' : ''

    async function handleSubmit() {
        if (busy.current || disabled || !guess) return
        busy.current = true
        version.current += 1
        setPending(true)
        setSubmitError('')
        try {
            const value = await submitLobbyGuess(getToken(), id, guess, game!.current_round.round_id)
            ended.current = hasEnded(value)
            setGame(value)
            timer.current?.settimer(value.current_round.finished ? 0 : value.current_round.seconds_left)
        } catch (err) {
            setSubmitError(err instanceof Error ? err.message : 'Unable to submit guess.')
        } finally {
            busy.current = false
            setPending(false)
        }
    }

    async function handleLeave() {
        if (leavingRef.current || busy.current) return
        leavingRef.current = true
        setLeaving(true)
        setLeaveError('')
        try {
            await leaveLobby(getToken(), id)
            stop()
            navigate('/homepage', { replace: true })
        } catch (err) {
            setLeaveError(err instanceof Error ? err.message : 'Unable to leave the game.')
            leavingRef.current = false
            setLeaving(false)
        }
    }

    return (
        <main className="multiplayer-page">
          <header className="multiplayer-page__top game-hud">
            <span className="game-hud__round">{game ? `Round ${game.current_round.number}` : 'Round —'}</span>
            <Countdown ref={timer} />
            <span className="game-hud__score">HP: {game && userId !== null ? (game.points[userId] ?? 0).toLocaleString() : '—'}</span>
            <ConnectionBanner status={status} />
          </header>
          {gameEnded ? <section className="multiplayer-page__loading" aria-label="Game results">
              <div><h2>Game over</h2>
                <p>The game has ended.</p>
                {userId !== null && <p>Remaining HP: {game.points[userId] ?? 0}</p>}
                <ol>{game.final_results?.map((player) => <li key={player.player_id}>
                  #{player.rank} {player.username}: {player.final_score.toLocaleString()} HP
                </li>)}</ol>
                <button type="button" onClick={() => navigate('/leaderboard?mode=lobby')}>View leaderboard</button>
              </div>
            </section> : game ? <GameCanvas
            key={`${game.current_round.number}:${game.current_round.pano_id}`}
            panoId={game.current_round.pano_id} onGuessChange={setGuess} disabled={disabled} />
            : <div className="multiplayer-page__loading" role="status">
                {error ? 'Waiting for the lobby street view. Retrying…' : 'Loading lobby street view…'}
              </div>}
          <footer className="multiplayer-page__bottom game-footer">
            <div className="multiplayer-page__controls game-controls">
              <button type="button" disabled={disabled || !guess} onClick={() => void handleSubmit()}>
                {gameEnded ? 'Game over' : pending ? 'Submitting…' : submitted ? 'Submitted' : 'Submit guess'}
              </button>
              <label htmlFor="multiplayer-result">Result</label>
              <input id="multiplayer-result" readOnly value={resultText}
                placeholder="Submit a guess to see your result" />
              <button className="game-exit" type="button" disabled={leaving || pending}
                onClick={() => void handleLeave()}>{leaving ? 'Leaving…' : 'Exit game'}</button>
            </div>
            {submitError && <p className="multiplayer-page__error" role="alert">{submitError}</p>}
            {error && <p className="multiplayer-page__error" role="alert">{error}</p>}
            {leaveError && <p className="multiplayer-page__error" role="alert">{leaveError}</p>}
          </footer>
          <MessageBox messages={messages} send={send} connected={status === 'open'} />

        </main>
    )
}
