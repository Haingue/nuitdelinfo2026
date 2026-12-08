import { useEffect, useState } from 'react'
import { useSearch, useNavigate } from '@tanstack/react-router'
import LeaderboardHeader from '../components/LeaderboardHeader.jsx'
import ScoreComparison from '../components/ScoreComparison.jsx'
import TeamDetail from '../components/TeamDetail.jsx'
import TeamPodium from '../components/TeamPodium.jsx'
import TeamRow from '../components/TeamRow.jsx'
import { loadRescanData } from '../lib/data.js'

// Page /rescan?stamp=20261208T191746Z — affiche le leaderboard d'un rescan
// historique en chargeant rescan-leaderboard-<stamp>.json et
// rescan-history-<stamp>.json depuis ./data/.
export default function RescanPage() {
  const { stamp } = useSearch({ from: '/rescan' })
  const navigate = useNavigate()
  const [inputStamp, setInputStamp] = useState('')
  const [teams, setTeams] = useState([])
  const [history, setHistory] = useState({})
  const [prevRanks, setPrevRanks] = useState(null)
  const [selected, setSelected] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!stamp) {
      setLoading(false)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)

    async function refresh() {
      try {
        const { leaderboard, history: hist } = await loadRescanData(stamp)
        if (cancelled) return
        setPrevRanks(Object.fromEntries(teams.map((t) => [t.team, t.rank])))
        setTeams(leaderboard)
        setHistory(hist)
        setLoading(false)
      } catch (err) {
        if (cancelled) return
        setError(err.message)
        setLoading(false)
      }
    }

    refresh()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stamp])

  const podium = teams.slice(0, 3)
  const rest = teams.slice(3)

  const handleSubmit = (e) => {
    e.preventDefault()
    const s = inputStamp.trim()
    if (!s) return
    navigate({ to: '/rescan', search: { stamp: s }, replace: false })
  }

  // Aucun stamp fourni : afficher le formulaire de saisie
  if (!stamp) {
    return (
      <main className="mx-auto max-w-5xl px-6 py-16">
        <div className="mx-auto max-w-md rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-component-surface)] p-6">
          <h1 className="text-lg font-semibold text-[var(--color-foreground-primary)]">
            Rescan historique
          </h1>
          <p className="mt-2 text-sm text-[var(--color-foreground-secondary)]">
            Entrez le stamp d'un rescan (ex. <code className="font-mono">20261208T191746Z</code>)
            pour charger <code className="font-mono">rescan-leaderboard-&lt;stamp&gt;.json</code> et{' '}
            <code className="font-mono">rescan-history-&lt;stamp&gt;.json</code>.
          </p>
          <form onSubmit={handleSubmit} className="mt-4 flex gap-2">
            <input
              type="text"
              value={inputStamp}
              onChange={(e) => setInputStamp(e.target.value)}
              placeholder="20261208T191746Z"
              className="flex-1 rounded-md border border-[var(--color-border-subtle)] bg-[var(--color-component-surface-muted)] px-3 py-2 font-mono text-sm text-[var(--color-foreground-primary)] focus:border-[var(--color-border-primary-default)] focus:outline-none"
            />
            <button
              type="submit"
              disabled={!inputStamp.trim()}
              className="rounded-md bg-[var(--color-fill-primary-default)] px-4 py-2 text-sm font-medium text-[var(--color-foreground-contrast-emphasis)] transition-opacity hover:opacity-90 disabled:opacity-40"
            >
              Charger
            </button>
          </form>
        </div>
      </main>
    )
  }

  return (
    <>
      {/* Bandeau rescan */}
      <div className="border-b border-[var(--color-border-subtle)] bg-[var(--color-component-surface)]">
        <div className="mx-auto max-w-5xl px-6 py-2 text-xs text-[var(--color-foreground-secondary)]">
          Rescan historique — stamp <code className="font-mono">{stamp}</code>
        </div>
      </div>

      {error && (
        <main className="mx-auto max-w-5xl px-6 py-16 text-center">
          <p className="text-[var(--color-fill-error-default)]">
            Impossible de charger le rescan : {error}
          </p>
          <p className="mt-2 text-sm text-[var(--color-foreground-secondary)]">
            Vérifiez que les fichiers <code>data/rescan-leaderboard-{stamp}.json</code> et{' '}
            <code>data/rescan-history-{stamp}.json</code> existent.
          </p>
        </main>
      )}

      {loading && !error && (
        <main className="mx-auto max-w-5xl px-6 py-16 text-center">
          <p className="animate-pulse text-[var(--color-foreground-secondary)]">
            Chargement du rescan {stamp}…
          </p>
        </main>
      )}

      {!loading && !error && (
        <>
          {podium.length > 0 && (
            <TeamPodium teams={podium} onSelect={setSelected} />
          )}

          <main className="mx-auto mt-8 max-w-5xl px-6 pb-16">
            <ScoreComparison history={history} />
            {rest.length === 0 && podium.length === 0 && (
              <p className="text-center text-[var(--color-foreground-secondary)]">
                Aucune équipe dans ce rescan.
              </p>
            )}
            <ul className="space-y-2">
              {rest.map((t) => (
                <TeamRow
                  key={t.team}
                  team={t}
                  history={history}
                  prevRank={prevRanks?.[t.team]}
                  onSelect={() => setSelected(t)}
                />
              ))}
            </ul>
          </main>

          {selected && (
            <TeamDetail
              team={selected}
              history={history}
              onClose={() => setSelected(null)}
            />
          )}
        </>
      )}
    </>
  )
}
