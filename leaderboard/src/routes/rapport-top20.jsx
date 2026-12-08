import { useEffect, useState } from 'react'
import { loadRapportTop20 } from '../lib/data.js'

function formatDate(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('fr-FR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function ScoreBreakdown({ breakdown }) {
  if (!breakdown) return null
  const entries = [
    ['Qualité', breakdown.qualite],
    ['Pente', breakdown.pente],
    ['Résilience', breakdown.resilience],
    ['Heijunka', breakdown.heijunka],
    ['Bonus/Malus', breakdown.bonus_malus],
  ]
  const max = Math.max(...entries.map(([, v]) => Math.abs(v ?? 0)), 1)
  return (
    <div className="mt-2 space-y-1">
      {entries.map(([label, value]) => (
        <div key={label} className="flex items-center gap-2 text-xs">
          <span className="w-24 shrink-0 text-[var(--color-foreground-secondary)]">{label}</span>
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-[var(--color-component-surface-muted)]">
            <div
              className={`h-full rounded-full ${
                (value ?? 0) < 0
                  ? 'bg-[var(--color-fill-error-default)]'
                  : 'bg-[var(--color-fill-success-default)]'
              }`}
              style={{ width: `${Math.min(100, (Math.abs(value ?? 0) / max) * 100)}%` }}
            />
          </div>
          <span className="w-10 text-right font-mono text-[var(--color-foreground-primary)]">
            {value ?? 0}
          </span>
        </div>
      ))}
    </div>
  )
}

function TeamCard({ team }) {
  const demoUrl = team.demo_url && team.demo_url !== 'local' ? team.demo_url : null
  return (
    <li className="rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-component-surface)] p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[var(--color-fill-primary-default)] text-sm font-black text-[var(--color-foreground-contrast-emphasis)]">
            {team.rank}
          </span>
          <div>
            <h3 className="font-semibold text-[var(--color-foreground-primary)]">{team.team}</h3>
            <a
              href={`https://github.com/${team.repo}`}
              target="_blank"
              rel="noopener noreferrer"
              className="text-xs text-[var(--color-foreground-primary-on-neutral-default)] hover:underline"
            >
              {team.repo}
            </a>
          </div>
        </div>
        <div className="text-right">
          <div className="font-mono text-2xl font-semibold text-[var(--color-foreground-primary-on-neutral-default)]">
            {team.score?.total?.toFixed(2)}
          </div>
          <span className="text-[10px] uppercase tracking-wide text-[var(--color-foreground-secondary)]">
            {team.score?.eligible ? 'éligible' : 'non éligible'}
          </span>
        </div>
      </div>

      {team.project_summary && (
        <p className="mt-3 line-clamp-3 text-sm leading-relaxed text-[var(--color-foreground-secondary)]">
          {team.project_summary}
        </p>
      )}

      <div className="mt-3 flex flex-wrap gap-2 text-xs">
        {team.project_type && (
          <span className="rounded-full border border-[var(--color-border-subtle)] px-2.5 py-1 text-[var(--color-foreground-secondary)]">
            {team.project_type}
          </span>
        )}
        {demoUrl && (
          <a
            href={demoUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="rounded-full border border-[var(--color-border-primary-default)] px-2.5 py-1 font-medium text-[var(--color-foreground-primary-on-neutral-default)] hover:bg-[var(--color-fill-primary-muted)]"
          >
            Voir la démo
          </a>
        )}
      </div>

      <ScoreBreakdown breakdown={team.score?.breakdown} />

      {team.contributors && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-[var(--color-foreground-secondary)] hover:text-[var(--color-foreground-primary)]">
            {team.contributors.count} contributeur{team.contributors.count > 1 ? 's' : ''} ·{' '}
            {team.contributors.commits_in_window} commits
          </summary>
          <ul className="mt-2 space-y-1 pl-4">
            {team.contributors.commit_distribution?.map((c) => (
              <li key={c.name} className="flex items-center justify-between text-xs text-[var(--color-foreground-secondary)]">
                <span className="truncate">{c.name}</span>
                <span className="ml-4 shrink-0 font-mono">{c.commits} commits</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  )
}

export default function RapportTop20Page() {
  const [report, setReport] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    loadRapportTop20()
      .then((data) => {
        if (!cancelled) setReport(data)
      })
      .catch((err) => {
        if (!cancelled) setError(err)
      })
    return () => {
      cancelled = true
    }
  }, [])

  if (error) {
    return (
      <main className="mx-auto max-w-5xl px-6 py-16 text-center">
        <p className="text-[var(--color-foreground-error-default)]">
          Impossible de charger le rapport : {error.message}
        </p>
      </main>
    )
  }

  if (!report) {
    return (
      <main className="mx-auto max-w-5xl px-6 py-16 text-center">
        <p className="animate-pulse text-[var(--color-foreground-secondary)]">
          Chargement du rapport…
        </p>
      </main>
    )
  }

  return (
    <main className="mx-auto max-w-5xl px-6 py-8 pb-16">
      <header className="mb-8">
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--color-foreground-primary)]">
          {report.report}
        </h1>
        {report.window && (
          <p className="mt-1 text-sm text-[var(--color-foreground-secondary)]">
            Fenêtre : {formatDate(report.window.start)} → {formatDate(report.window.end)}
            {report.window.end_note && (
              <span className="block text-xs italic">{report.window.end_note}</span>
            )}
          </p>
        )}
        {report.notes?.length > 0 && (
          <ul className="mt-3 space-y-1 text-xs text-[var(--color-foreground-secondary)]">
            {report.notes.map((note, i) => (
              <li key={i} className="flex gap-2">
                <span aria-hidden="true">·</span>
                <span>{note}</span>
              </li>
            ))}
          </ul>
        )}
      </header>

      <ol className="space-y-4">
        {report.teams?.map((team) => (
          <TeamCard key={`${team.rank}-${team.repo}`} team={team} />
        ))}
      </ol>
    </main>
  )
}
