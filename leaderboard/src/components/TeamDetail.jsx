import { useEffect } from 'react'
import BreakdownChart from './BreakdownChart.jsx'
import HistoryChart from './HistoryChart.jsx'
import MascotCrossing from './MascotCrossing.jsx'
import RepositoryLink from './RepositoryLink.jsx'
import ProjectLink from './ProjectLink.jsx'

export default function TeamDetail({ team, history, onClose }) {
  useEffect(() => {
    const onKey = (event) => event.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const snapshots = history[team.team] || []
  const testStatusLabels = {
    passed: 'réussis',
    failed: 'échec',
    not_found: 'aucune suite détectée',
    unavailable: 'indisponible',
  }
  const quality = team.details?.quality_breakdown
  const qualityRows = quality
    ? [
        ['Quality Gate SonarCloud', quality.gate, 20],
        [
          `Maintenabilité Sonar (${quality.maintainability_rating ?? 'N/D'})`,
          quality.maintainability,
          15,
        ],
        [
          `Sécurité Sonar (${quality.security_rating ?? 'N/D'})`,
          quality.security,
          10,
        ],
        [
          `Couverture Sonar (${quality.coverage_percent ?? 'N/D'}%)`,
          quality.coverage,
          10,
        ],
        [
          'Dépendances sans vulnérabilité HIGH/CRITICAL',
          quality.supply_chain,
          5,
        ],
      ]
    : []

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div className="absolute inset-0 bg-[var(--color-surface-dim-neutral-default)] backdrop-blur-sm animate-fade-in" />
      <div
        className="animate-slide-up relative max-h-[90vh] w-full max-w-3xl overflow-y-auto
        rounded-2xl border border-[var(--color-border-default)] bg-[var(--color-component-surface-subtle)] p-6 shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <MascotCrossing />
        <div className="flex items-start justify-between">
          <h2 className="text-2xl font-black text-[var(--color-foreground-primary)]">
            {team.team}
          </h2>
          <div className="text-right">
            <div className="font-mono text-3xl font-semibold text-[var(--color-foreground-primary-on-neutral-default)]">
              {(team.score ?? 0).toFixed(1)}
            </div>
            <div className="text-xs text-[var(--color-foreground-secondary)]">
              points · #{team.rank}
            </div>
          </div>
        </div>
        <div className={`flex items-start justify-between`}>
          <RepositoryLink className={`${team?.repo ? '' : 'hidden'}`} repository_name={team.repo} />
          <ProjectLink className={`${team?.demo_url ? '' : 'hidden'}`} project_url={team.demo_url} />
        </div>

        <div className="mt-6">
          <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-[var(--color-foreground-secondary)]">
            📈 Progression des scores dans la nuit
          </h3>
          <HistoryChart snapshots={snapshots} />
        </div>

        <div className="mt-6">
          <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-[var(--color-foreground-secondary)]">
            📊 Détail actuel par type de score
          </h3>
          <BreakdownChart breakdown={team.breakdown} />
          {quality && (
            <div className="mt-4 border-t border-[var(--color-border-subtle)] pt-3">
              <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--color-foreground-secondary)]">
                Détail qualité · {quality.total}/60
              </h4>
              <dl className="space-y-1 text-sm">
                {qualityRows.map(([label, points, max]) => (
                  <div
                    key={label}
                    className="flex items-center justify-between gap-4"
                  >
                    <dt className="text-[var(--color-foreground-secondary)]">
                      {label}
                    </dt>
                    <dd className="text-right tabular-nums text-[var(--color-foreground-primary)]">
                      {points}/{max}
                    </dd>
                  </div>
                ))}
              </dl>
              {(quality.technical_debt_minutes != null ||
                quality.technical_debt_ratio_percent != null) && (
                <p className="mt-2 text-xs text-[var(--color-foreground-secondary)]">
                  Dette technique Sonar :{' '}
                  {quality.technical_debt_minutes ?? 'N/D'} min
                  {quality.technical_debt_ratio_percent != null &&
                    ` · ratio ${quality.technical_debt_ratio_percent}%`}
                  {quality.code_smells != null &&
                    ` · ${quality.code_smells} code smells`}
                </p>
              )}
            </div>
          )}
          {team.details?.tests && (
            <p className="mt-3 text-sm text-[var(--color-foreground-secondary)]">
              Tests CI :{' '}
              <span className="text-[var(--color-foreground-primary)]">
                {testStatusLabels[team.details.tests.status] ??
                  team.details.tests.status}
              </span>
              {team.details.tests.failed_tests > 0 &&
                ` · ${team.details.tests.failed_tests} test(s) en échec`}
              {team.details.tests.frameworks &&
                ` · ${team.details.tests.frameworks}`}
            </p>
          )}
        </div>

        {(() => {
          const adj = team.manual_adjustments
          const hasAdj = adj && (adj.bonus?.length > 0 || adj.penalty?.length > 0)
          if (!hasAdj) return null
          return (
            <div className="mt-6">
              <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-[var(--color-foreground-secondary)]">
                ⚖️ Ajustements manuels
              </h3>
              <div className="flex flex-wrap gap-2">
                {adj.bonus?.map((b, i) => (
                  <span
                    key={`bonus-${i}`}
                    title={b.reason || 'Bonus manuel'}
                    className="inline-flex cursor-help items-center gap-1 rounded-full border border-[var(--color-border-success-default)] bg-[var(--color-fill-success-subtle)] px-3 py-1 text-xs font-semibold text-[var(--color-foreground-success-default)]"
                  >
                    +{b.value} pts
                  </span>
                ))}
                {adj.penalty?.map((p, i) => (
                  <span
                    key={`penalty-${i}`}
                    title={p.reason || 'Malus manuel'}
                    className="inline-flex cursor-help items-center gap-1 rounded-full border border-[var(--color-border-error-default)] bg-[var(--color-fill-error-subtle)] px-3 py-1 text-xs font-semibold text-[var(--color-foreground-error-default)]"
                  >
                    {p.value} pts
                  </span>
                ))}
              </div>
              {adj.total !== 0 && (
                <p className="mt-2 text-xs text-[var(--color-foreground-secondary)]">
                  Total des ajustements :{' '}
                  <span className={adj.total > 0 ? 'font-semibold text-[var(--color-foreground-success-default)]' : 'font-semibold text-[var(--color-foreground-error-default)]'}>
                    {adj.total > 0 ? '+' : ''}{adj.total} pts
                  </span>
                </p>
              )}
            </div>
          )
        })()}

        <button
          onClick={onClose}
          className="mt-6 w-full rounded-lg border border-[var(--color-border-default)] py-2 text-sm
            text-[var(--color-foreground-primary)] transition-colors hover:border-[var(--color-border-neutral-default)] hover:bg-[var(--color-component-surface-muted)]"
        >
          Fermer (Échap)
        </button>
      </div>
    </div>
  )
}
