#!/usr/bin/env python3
"""
TPS Challenge — Rescan historique par grille de 15 minutes.

Pour chaque équipe inscrite (teams/*.yml), ce script rejoue le scoring à
des points précis de la fenêtre du défi : par défaut, pour chaque créneau
de 15 minutes entre WINDOW_START et WINDOW_END, le commit le plus proche
du créneau est retenu (ex. commits à 00:14, 00:25, 00:44, 00:50 ->
créneaux 00:15, 00:30, 00:45, 01:00). Trois fichiers sont écrits dans
le répertoire de sortie (leaderboard.json et scores-history.json restent
intacts) :
  - rescan-<timestamp>.json            : rapport complet (snapshots)
  - rescan-leaderboard-<timestamp>.json : format data/leaderboard.json
                                          (dernier snapshot + rank)
  - rescan-history-<timestamp>.json     : format data/scores-history.json
                                          (historique par équipe)

Composantes recalculées à chaque commit cible, par reconstitution API à
ce point dans le temps :
  - heijunka (10) : entropie horaire des commits <= t (même formule que
    scoring/scoring.py)
  - éligibilité : nombre de commits <= t (seuil 20)
  - résilience (10) : redressements des runs CI <= t
  - qualité : historique des mesures SonarCloud (measures/search_history)
    à la date du créneau — measures/component?revision=<sha> ne retourne
    que les métriques actuelles, pas l'historique
  - pente (20) : trajectoire de la qualité sur les snapshots du rescan

CAS SONAR ABSENT / HISTORIQUE VIDE (phase 2) : si une équipe n'a pas de
projet SonarCloud ou aucun historique avant le commit cible, le snapshot
porte qualite=null et qualite_source="none" (avec la raison). Un
traitement ultérieur pourra remplacer ces entrées par de vrais re-scans
du code aux commits concernés (qualite_source="rescan") sans changer le
format du rapport : chaque snapshot est autonome et porte sa source.

Usage :
  python rescan.py --org Haingue --repo nuitdelinfo2026 [--team "Nom"] \
      [--slot-minutes 15] [--teams-dir teams] [--output-dir data]
Variables d'environnement :
  GITHUB_TOKEN      : PAT lecture publique (obligatoire)
  SONAR_TOKEN       : token SonarCloud lecture (obligatoire)
  WINDOW_START      : ISO datetime d'ouverture du défi, avec fuseau (obligatoire)
  WINDOW_END        : ISO datetime de clôture du défi, avec fuseau (obligatoire)
  SCORING_LOG_LEVEL : INFO par défaut, DEBUG pour les détails techniques
"""

import argparse
import glob
import json
import logging
import math
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests
import yaml

GITHUB_API = "https://api.github.com"
SONAR_API = "https://sonarcloud.io/api"
SCORING_VERSION = 2
RESCAN_VERSION = 1
MIN_COMMITS = 20                # seuil d'éligibilité trajectoire (cf. scoring.py)
COVERAGE_TARGET = 60.0          # % pour les 10 pts de couverture
DEFAULT_SLOT_MINUTES = 15

# Notes Sonar -> points (mêmes barèmes que scoring/scoring.py)
MAINTENABILITY_POINTS = {"A": 15, "B": 10, "C": 5, "D": 0, "E": 0}
SECURITY_POINTS = {"A": 10, "B": 6, "C": 3, "D": 0, "E": 0}

# Métriques SonarCloud consultées pour chaque commit (par revision=sha)
SONAR_METRICS = ("coverage", "code_smells", "sqale_index",
                 "sqale_rating", "sqale_debt_ratio", "security_rating", "ncloc")

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    level_name = os.environ.get("SCORING_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, None)
    if not isinstance(level, int):
        raise ValueError(
            f"SCORING_LOG_LEVEL invalide : {level_name}; utilisez INFO ou DEBUG."
        )
    logging.basicConfig(level=level,
                        format="%(asctime)s %(levelname)s %(message)s")


# ----------------------------------------------------------------------
# HTTP (mêmes comportements que scoring.py : backoff sur 403 GitHub)
# ----------------------------------------------------------------------
def gh_get(url: str, token: str, **params) -> requests.Response:
    import time
    r = requests.get(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }, params=params, timeout=30)
    if r.status_code == 403:  # rate limit : backoff simple
        delay = int(r.headers.get("Retry-After", 60))
        logger.warning("GitHub 403 pour %s : nouvelle tentative dans %s s", url, delay)
        time.sleep(delay)
        return gh_get(url, token, **params)
    return r


def sonar_get(path: str, token: str, **params) -> requests.Response:
    return requests.get(f"{SONAR_API}{path}", auth=(token, ""),
                        params=params, timeout=30)


# ----------------------------------------------------------------------
# Équipes (même source de vérité que le batch : teams/<slug>.yml)
# ----------------------------------------------------------------------
@dataclass
class Team:
    name: str
    repo_full: str
    sonar_org: str
    manual_adjustments: dict = None  # bonus/penalty saisis à la main dans teams/<slug>.yml

    @property
    def project_key(self) -> str:
        owner, name = self.repo_full.split("/")
        return f"{owner}_{name}"

    @property
    def manual_total(self) -> float:
        """Somme des ajustements manuels (bonus + penalty) définis dans le yml."""
        if not self.manual_adjustments:
            return 0.0
        manual_bonus = self.manual_adjustments.get("bonus", []) or []
        manual_penalty = self.manual_adjustments.get("penalty", []) or []
        return round(
            sum(float(b.get("value", 0)) for b in manual_bonus)
            + sum(float(p.get("value", 0)) for p in manual_penalty),
            2,
        )


def resolve_inside_repo(path: str, label: str) -> str:
    """Résout un chemin fourni en argument CLI et refuse toute cible hors
    du dépôt (path traversal) : le chemin résolu doit rester strictement
    sous la racine du dépôt (cwd)."""
    root = os.path.realpath(os.getcwd())
    resolved = os.path.realpath(os.path.join(root, path))
    if resolved != root and not resolved.startswith(root + os.sep):
        raise ValueError(f"{label} doit rester dans le dépôt du défi : {path!r}")
    return resolved


def load_teams(teams_dir: str) -> list[Team]:
    teams_dir = resolve_inside_repo(teams_dir, "--teams-dir")
    teams = []
    for path in sorted(glob.glob(f"{teams_dir}/*.yml")):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not data or "team-name" not in data:
            print(f"[warn] {path} invalide, ignoré", file=sys.stderr)
            continue
        teams.append(Team(data["team-name"], data["repo"],
                          data.get("sonar-org", ""),
                          manual_adjustments=data.get("manual-adjustments", {})))
    logger.info("%s equipe(s) chargee(s) depuis %s", len(teams),
                os.path.abspath(teams_dir))
    return teams


# ----------------------------------------------------------------------
# Fenêtre du défi
# ----------------------------------------------------------------------
def parse_window(value: str, label: str) -> datetime:
    if not value:
        raise ValueError(
            f"{label} absent : définissez la variable de dépôt à la date/heure "
            "(ISO 8601 avec fuseau, par ex. 2026-12-03T12:00:00+01:00)."
        )
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError(f"{label} doit inclure un fuseau horaire ISO 8601.")
    return parsed


def commit_time(commit: dict) -> datetime:
    return datetime.fromisoformat(
        commit["commit"]["author"]["date"].replace("Z", "+00:00"))


# ----------------------------------------------------------------------
# Données GitHub : commits et runs CI de la fenêtre
# ----------------------------------------------------------------------
def fetch_commits(team: Team, token: str, since: datetime,
                  until: datetime) -> list[dict]:
    commits, page = [], 1
    while True:
        r = gh_get(f"{GITHUB_API}/repos/{team.repo_full}/commits", token,
                   since=since.isoformat(), until=until.isoformat(),
                   per_page=100, page=page)
        if r.status_code != 200 or not r.json():
            break
        commits.extend(r.json())
        if len(r.json()) < 100:
            break
        page += 1
    return commits


def fetch_workflow_runs(team: Team, token: str) -> list[dict]:
    """Runs du workflow d'appel : base de la résilience Jidoka."""
    r = gh_get(f"{GITHUB_API}/repos/{team.repo_full}/actions/runs", token,
               per_page=100, status="completed")
    if r.status_code != 200:
        logger.warning("[%s] Runs CI indisponibles : HTTP %s",
                       team.repo_full, r.status_code)
        return []
    return [run for run in r.json().get("workflow_runs", [])
            if run["name"] == "TPS Challenge — Appel de l'usine qualité"]


# ----------------------------------------------------------------------
# Sélection des commits cibles : un par créneau de `slot_minutes`
# ----------------------------------------------------------------------
def slot_starts(window_start: datetime, window_end: datetime,
                slot_minutes: int) -> list[datetime]:
    """Créneaux alignés sur les quarts d'heure UTC dans la fenêtre."""
    slots = []
    utc_start = window_start.astimezone(timezone.utc)
    first = utc_start.replace(
        minute=(utc_start.minute // slot_minutes) * slot_minutes,
        second=0, microsecond=0)
    if first < window_start:
        first += timedelta(minutes=slot_minutes)
    while first <= window_end:
        slots.append(first)
        first += timedelta(minutes=slot_minutes)
    return slots


def select_grid_commits(commits: list[dict], window_start: datetime,
                        window_end: datetime,
                        slot_minutes: int = DEFAULT_SLOT_MINUTES) -> list[dict]:
    """Pour chaque créneau (chronologique), le commit non retenu le plus
    proche du créneau, parmi ceux dont la date ne dépasse pas la fin du
    créneau + moitié de grille (un commit ne peut pas être volé par un
    créneau futur). Retourne une liste de {"slot", "commit"} triée.

    Ex. commits à 00:14, 00:25, 00:44, 00:50 -> créneaux 00:15, 00:30,
    00:45, 01:00.
    """
    half = timedelta(minutes=slot_minutes / 2)
    remaining = sorted(commits, key=commit_time)
    selected = []
    for slot in slot_starts(window_start, window_end, slot_minutes):
        candidates = [c for c in remaining
                      if commit_time(c) <= slot + half]
        if not candidates:
            continue
        best = min(candidates, key=lambda c: abs(commit_time(c) - slot))
        remaining.remove(best)
        selected.append({"slot": slot, "commit": best})
    return selected


# ----------------------------------------------------------------------
# Barème (sous-ensembles reconstituables historiquement)
# ----------------------------------------------------------------------
def heijunka_score(commit_times: list[datetime]) -> float:
    """10 pts : entropie de Shannon de la distribution horaire des commits
    (identique à scoring/scoring.py)."""
    if not commit_times:
        return 0.0
    buckets: dict[int, int] = {}
    for t in commit_times:
        buckets[t.hour] = buckets.get(t.hour, 0) + 1
    total = sum(buckets.values())
    entropy = -sum((n / total) * math.log2(n / total)
                   for n in buckets.values())
    max_entropy = math.log2(len(buckets)) or 1.0
    return round(10 * entropy / max_entropy, 2) + 0.0  # +0.0 : évite -0.0 dans le JSON


def sonar_rating_letter(value) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip().upper()
    if text in {"A", "B", "C", "D", "E"}:
        return text
    try:
        return {1: "A", 2: "B", 3: "C", 4: "D", 5: "E"}[int(float(text))]
    except (ValueError, KeyError):
        return None


def numeric_measure(value) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def resilience_upto(runs: list[dict], when: datetime) -> dict:
    """Résilience (10) à l'instant `when` : 2.5 pts par run rouge repassé
    au vert, plafonné à 10 (même règle que scoring.py)."""
    past = sorted((r for r in runs
                   if datetime.fromisoformat(
                       r["created_at"].replace("Z", "+00:00")) <= when),
                  key=lambda r: r["created_at"])
    red, recoveries, ever_red = 0, 0, False
    for run in past:
        if run["conclusion"] == "failure":
            red += 1
            ever_red = True
        else:
            if red:
                recoveries += 1
            red = 0
    return {
        "recoveries": recoveries,
        "resilience": min(recoveries * 2.5, 10),
        "never_red": not ever_red,
        "runs_examined": len(past),
    }


# ----------------------------------------------------------------------
# Qualité à un instant passé : historique SonarCloud (phase 1) ou trou
# laissé pour un re-scan ultérieur du code à ce commit (phase 2).
# ----------------------------------------------------------------------
@dataclass
class QualityAtTime:
    measures: Optional[dict]
    gate: Optional[bool]
    source: str            # "sonar_history" | "none"
    reason: str = ""
    analysis_sha: str = ""  # SHA de l'analyse SonarCloud effectivement utilisée


def _fetch_measures_history(team: Team, token: str) -> dict[str, list[tuple[datetime, Optional[str]]]]:
    """Historique complet des métriques SonarCloud via measures/search_history.

    Retourne {metric: [(date, value), ...] trié par date croissante}.
    C'est la seule API SonarCloud qui permette de remonter dans le temps :
    measures/component?revision=<sha> retourne toujours les métriques
    actuelles de la branche, quel que soit le SHA.
    """
    history: dict[str, list[tuple[datetime, Optional[str]]]] = {}
    page = 1
    while True:
        r = sonar_get("/measures/search_history", token,
                      component=team.project_key,
                      organization=team.sonar_org,
                      metrics=",".join(SONAR_METRICS),
                      ps=1000, p=page)
        if r.status_code != 200:
            logger.warning("[%s] measures/search_history HTTP %s (page %s)",
                           team.repo_full, r.status_code, page)
            break
        data = r.json()
        for m in data.get("measures", []):
            metric = m["metric"]
            for h in m.get("history", []):
                dt = datetime.fromisoformat(h["date"].replace("Z", "+00:00"))
                history.setdefault(metric, []).append((dt, h.get("value")))
        paging = data.get("paging", {})
        if page >= paging.get("pages", page):
            break
        page += 1
    for metric in history:
        history[metric].sort(key=lambda x: x[0])
    total_points = sum(len(v) for v in history.values())
    logger.info("[%s] Historique SonarCloud charge : %s metriques, %s points",
                team.repo_full, len(history), total_points)
    return history


def _measures_at_time(history: dict[str, list[tuple[datetime, Optional[str]]]],
                      when: datetime) -> Optional[dict]:
    """Pour chaque métrique, prend la valeur la plus récente antérieure à `when`.

    Si aucune métrique n'a de point antérieur à `when`, retourne None.
    """
    measures: dict[str, Optional[str]] = {}
    for metric, points in history.items():
        best: Optional[str] = None
        for dt, value in points:
            if dt <= when:
                best = value
            else:
                break
        if best is not None:
            measures[metric] = best
    return measures or None


def _gate_from_analysis(analysis: dict) -> Optional[bool]:
    """Extrait le statut du quality gate depuis les events d'une analyse."""
    for event in analysis.get("events", []):
        if event.get("category") == "QUALITY_GATE":
            return event.get("qualityGate", {}).get("status") == "OK"
    return None


def _list_analyses(team: Team, token: str) -> list[dict]:
    """Toutes les analyses SonarCloud du projet (paginated, ps=500)."""
    analyses, page = [], 1
    while True:
        r = sonar_get("/project_analyses/search", token,
                      project=team.project_key,
                      organization=team.sonar_org,
                      ps=500, p=page)
        if r.status_code != 200:
            logger.warning("[%s] project_analyses/search HTTP %s (page %s)",
                           team.repo_full, r.status_code, page)
            break
        batch = r.json().get("analyses", [])
        analyses.extend(batch)
        paging = r.json().get("paging", {})
        if page >= paging.get("pages", page):
            break
        page += 1
    return analyses


def fetch_quality_at(team: Team, token: str, sha: str, when: datetime,
                     measures_history: dict[str, list[tuple[datetime, Optional[str]]]],
                     analyses: list[dict]) -> QualityAtTime:
    """Mesures SonarCloud à l'instant `when`, via l'historique (search_history).

    measures/component?revision=<sha> ne retourne jamais les métriques
    historiques — toujours les valeurs actuelles de la branche. On utilise
    donc measures/search_history chargé une fois par équipe, et pour chaque
    créneau on prend la valeur la plus récente antérieure à `when`.

    Le quality gate est déduit de la dernière analyse SonarCloud
    (project_analyses/search) antérieure à `when`.
    """
    measures = _measures_at_time(measures_history, when)
    if measures is None:
        return QualityAtTime(None, None, "none",
                             f"aucune mesure SonarCloud avant {when.isoformat()}")

    # Quality gate : dernière analyse antérieure au créneau
    gate: Optional[bool] = None
    prior = [a for a in analyses
             if datetime.fromisoformat(a["date"].replace("Z", "+00:00")) <= when]
    if prior:
        latest = max(prior, key=lambda a: a["date"])
        gate = _gate_from_analysis(latest)

    return QualityAtTime(measures, gate, "sonar_history", analysis_sha=sha)


def quality_from_measures(measures: dict, gate: Optional[bool]) -> dict:
    """Composante qualité (60) à partir des mesures SonarCloud du commit.

    Mêmes briques que scoring/scoring.py : gate 20, maintenabilité 15,
    sécurité 10, couverture 10, supply chain 5 (toujours 0 en rescan car
    pas d'historique Sonar pour Trivy). Les métriques brutes (dette,
    code smells, lignes) sont aussi exposées pour la pente.
    """
    sqale = sonar_rating_letter(measures.get("sqale_rating"))
    security = sonar_rating_letter(measures.get("security_rating"))
    coverage = numeric_measure(measures.get("coverage"))
    coverage_points = (round(min(max(coverage / COVERAGE_TARGET, 0), 1) * 10, 2)
                       if coverage is not None else 0)
    breakdown = {
        "gate": 20 if gate else 0,
        "gate_known": gate is not None,
        "maintainability": MAINTENABILITY_POINTS.get(sqale, 0) if sqale else 0,
        "maintainability_rating": sqale,
        "security": SECURITY_POINTS.get(security, 0) if security else 0,
        "security_rating": security,
        "coverage": coverage_points,
        "coverage_percent": coverage,
        "technical_debt_minutes": numeric_measure(measures.get("sqale_index")),
        "technical_debt_ratio_percent": numeric_measure(measures.get("sqale_debt_ratio")),
        "code_smells": numeric_measure(measures.get("code_smells")),
        "lines_of_code": numeric_measure(measures.get("ncloc")),
        "supply_chain": 0,   # pas d'historique Sonar : reconstitué en phase 2
        "supply_chain_known": False,
    }
    breakdown["total"] = round(sum(breakdown[k] for k in
                                   ("gate", "maintainability", "security",
                                    "coverage", "supply_chain")), 2)
    return breakdown


# ----------------------------------------------------------------------
# Bonus / malus (mêmes règles que scoring/scoring.py)
# ----------------------------------------------------------------------
def compute_bonus_malus(s: dict, prev: Optional[dict], team: Team) -> float:
    """Bonus/malus à l'instant du snapshot, selon les règles du barème :
    +5 si jamais resté rouge jusqu'ici, -5 si régression vs snapshot
    précédent, -10 si quality gate rouge à cet instant, plus les
    ajustements manuels définis dans teams/<slug>.yml.
    """
    bonus = 0.0
    if s.get("never_red"):
        bonus += 5
    if prev is not None:
        prev_total = (prev.get("qualite") or 0) + (prev.get("pente") or 0) \
            + (prev.get("resilience") or 0) + (prev.get("heijunka") or 0) \
            + (prev.get("bonus_malus") or 0)
        cur_total = (s.get("qualite") or 0) + (s.get("pente") or 0) \
            + (s.get("resilience") or 0) + (s.get("heijunka") or 0)
        if cur_total < prev_total:
            bonus -= 5
    gate = None
    qb = s.get("quality_breakdown")
    if qb is not None:
        gate = qb.get("gate_known") and qb.get("gate", 0) > 0
    if gate is False:
        bonus -= 10
    bonus += team.manual_total
    return round(bonus, 2)


# ----------------------------------------------------------------------
# Rescan d'une équipe
# ----------------------------------------------------------------------
def rescan_team(team: Team, cfg) -> dict:
    commits = fetch_commits(team, cfg.gh_token, cfg.window_start, cfg.window_end)
    runs = fetch_workflow_runs(team, cfg.gh_token)
    selected = select_grid_commits(commits, cfg.window_start, cfg.window_end,
                                   cfg.slot_minutes)
    logger.info("[%s] %s commits dans la fenêtre, %s créneaux retenus",
                team.repo_full, len(commits), len(selected))

    # Historique SonarCloud chargé une fois pour toute l'équipe :
    # métriques (search_history) + analyses (pour le quality gate).
    measures_history = _fetch_measures_history(team, cfg.sonar_token)
    analyses = _list_analyses(team, cfg.sonar_token)

    snapshots = []
    for entry in selected:
        commit, slot = entry["commit"], entry["slot"]
        t = commit_time(commit)
        times_upto = [commit_time(c) for c in commits if commit_time(c) <= t]
        res = resilience_upto(runs, t)
        quality_at = fetch_quality_at(team, cfg.sonar_token, commit["sha"], slot,
                                      measures_history, analyses)
        if quality_at.source == "sonar_history":
            breakdown = quality_from_measures(quality_at.measures, quality_at.gate)
            qualite = breakdown["total"]
        else:
            breakdown = None
            qualite = None
        snapshots.append({
            "slot": slot.isoformat(),
            "sha": commit["sha"],
            "commit_date": t.isoformat(),
            "commits_count": len(times_upto),
            "heijunka": heijunka_score(times_upto),
            "resilience": res["resilience"],
            "recoveries": res["recoveries"],
            "never_red": res["never_red"],
            # qualite=null + qualite_source="none" : trou réservé à la
            # phase 2 (re-scan du code au commit) si pas d'historique Sonar
            "qualite": qualite,
            "qualite_source": quality_at.source,
            "qualite_reason": quality_at.reason,
            "analysis_sha": quality_at.analysis_sha or None,
            "quality_breakdown": breakdown,
            "eligible": len(times_upto) >= MIN_COMMITS and quality_at.gate is True,
        })

    # Pente (20) sur la trajectoire reconstituée : première vs dernière
    # qualité disponible du rescan (même formule que scoring.py).
    with_quality = [s for s in snapshots if s["qualite"] is not None]
    first_quality = with_quality[0]["qualite"] if with_quality else None
    for s in snapshots:
        if s["qualite"] is not None and first_quality is not None:
            s["pente"] = min(round(max((s["qualite"] - first_quality) / 30 * 20, 0), 2), 20)
        else:
            s["pente"] = None

    # Bonus/malus (C) à chaque snapshot, en comparant avec le précédent.
    prev_snap = None
    for s in snapshots:
        s["bonus_malus"] = compute_bonus_malus(s, prev_snap, team)
        prev_snap = s

    return {
        "team": team.name,
        "repo": team.repo_full,
        "sonar_org": team.sonar_org,
        "commits_in_window": len(commits),
        "snapshots": snapshots,
    }


# ----------------------------------------------------------------------
# Export vers les formats leaderboard.json et scores-history.json
# ----------------------------------------------------------------------
def snapshot_total(s: dict) -> float:
    """Score total d'un snapshot (mêmes composantes que leaderboard.json)."""
    return round(
        (s.get("qualite") or 0) +
        (s.get("pente") or 0) +
        (s.get("resilience") or 0) +
        (s.get("heijunka") or 0) +
        (s.get("bonus_malus") or 0),
        2
    )


def build_leaderboard(results: list[dict], cfg) -> list[dict]:
    """Construit une liste au format data/leaderboard.json à partir des
    résultats du rescan : pour chaque équipe, le dernier snapshot (le plus
    récent) sert de score final, avec rank calculé sur le score total."""
    entries = []
    for r in results:
        if "error" in r or not r.get("snapshots"):
            continue
        last = max(r["snapshots"], key=lambda s: s["slot"])
        qualite = last.get("qualite")
        pente = last.get("pente")
        resilience = last.get("resilience") or 0
        heijunka = last.get("heijunka") or 0
        bonus_malus = last.get("bonus_malus") or 0
        total = snapshot_total(last)
        entry = {
            "team": r["team"],
            "repo": r["repo"],
            "score": total,
            "breakdown": {
                "qualite": qualite if qualite is not None else 0,
                "pente": pente if pente is not None else 0,
                "resilience": resilience,
                "heijunka": heijunka,
                "bonus_malus": bonus_malus,
            },
            "eligible": last.get("eligible", False),
            "timestamp": last["commit_date"],
            "details": {
                "measures": {},
                "commits": last.get("commits_count", 0),
                "window_start": cfg.window_start.isoformat(),
                "recoveries": last.get("recoveries", 0),
                "quality_breakdown": last.get("quality_breakdown"),
                "slot": last["slot"],
                "sha": last["sha"],
                "qualite_source": last.get("qualite_source"),
            },
        }
        entries.append(entry)
    # Tri par score décroissant puis nom d'équipe, et attribution du rank
    entries.sort(key=lambda e: (-e["score"], e["team"]))
    for i, e in enumerate(entries, 1):
        e["rank"] = i
    return entries


def build_history(results: list[dict]) -> dict:
    """Construit un objet au format data/scores-history.json : pour chaque
    équipe, la liste de ses snapshots avec ts, scoring_version, total et
    composantes."""
    history = {}
    for r in results:
        if "error" in r or not r.get("snapshots"):
            continue
        team_name = r["team"]
        history[team_name] = []
        for s in r["snapshots"]:
            history[team_name].append({
                "ts": s["commit_date"],
                "scoring_version": SCORING_VERSION,
                "total": snapshot_total(s),
                "qualite": s.get("qualite") if s.get("qualite") is not None else 0,
                "pente": s.get("pente") if s.get("pente") is not None else 0,
                "resilience": s.get("resilience") or 0,
                "heijunka": s.get("heijunka") or 0,
                "bonus_malus": s.get("bonus_malus") or 0,
            })
    return history


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------
def main() -> None:
    configure_logging()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--org", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--team", default=None,
                   help="nom d'équipe exact à rescanner (défaut : toutes)")
    p.add_argument("--slot-minutes", type=int, default=DEFAULT_SLOT_MINUTES)
    p.add_argument("--teams-dir", default="teams")
    p.add_argument("--output-dir", default="data")
    p.add_argument("--window-start", default=os.environ.get("WINDOW_START"))
    p.add_argument("--window-end", default=os.environ.get("WINDOW_END"))
    args = p.parse_args()

    cfg = argparse.Namespace(
        gh_token=os.environ["GITHUB_TOKEN"],
        sonar_token=os.environ["SONAR_TOKEN"],
        window_start=parse_window(args.window_start, "WINDOW_START"),
        window_end=parse_window(args.window_end, "WINDOW_END"),
        slot_minutes=args.slot_minutes,
    )
    if cfg.window_end <= cfg.window_start:
        raise ValueError("WINDOW_END doit être postérieur à WINDOW_START.")
    # chemins fournis en CLI : jamais hors du dépôt (path traversal)
    args.teams_dir = resolve_inside_repo(args.teams_dir, "--teams-dir")
    args.output_dir = resolve_inside_repo(args.output_dir, "--output-dir")
    logger.info("Rescan | fenêtre %s -> %s | grille %s min | dépôt du défi=%s/%s",
                cfg.window_start.isoformat(), cfg.window_end.isoformat(),
                cfg.slot_minutes, args.org, args.repo)

    teams = load_teams(args.teams_dir)
    if args.team:
        teams = [t for t in teams if t.name == args.team]
        if not teams:
            raise ValueError(f"Aucune équipe nommée '{args.team}' dans {args.teams_dir}/")

    results = []
    for team in teams:
        try:
            results.append(rescan_team(team, cfg))
        except Exception as e:  # une équipe ne casse jamais le rescan
            logger.error("Echec rescan pour %s | %s | erreur=%s",
                         team.name, team.repo_full, type(e).__name__)
            results.append({"team": team.name, "repo": team.repo_full,
                            "error": str(e)})

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rescan_version": RESCAN_VERSION,
        "scoring_version": SCORING_VERSION,
        "window_start": cfg.window_start.isoformat(),
        "window_end": cfg.window_end.isoformat(),
        "slot_minutes": cfg.slot_minutes,
        "teams": results,
    }
    os.makedirs(args.output_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    # Rapport rescan complet (format interne, inchangé)
    out_path = os.path.join(args.output_dir, f"rescan-{stamp}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # Export format leaderboard.json (dernier snapshot + rank)
    leaderboard = build_leaderboard(results, cfg)
    lb_path = os.path.join(args.output_dir, f"rescan-leaderboard-{stamp}.json")
    with open(lb_path, "w", encoding="utf-8") as f:
        json.dump(leaderboard, f, ensure_ascii=False, indent=2)

    # Export format scores-history.json (tous les snapshots par équipe)
    history = build_history(results)
    hist_path = os.path.join(args.output_dir, f"rescan-history-{stamp}.json")
    with open(hist_path, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    n_snapshots = sum(len(r.get("snapshots", [])) for r in results)
    logger.info("Rescan termine : %s equipes | %s snapshots", len(results), n_snapshots)
    logger.info("  rapport   = %s", os.path.abspath(out_path))
    logger.info("  leaderboard = %s (%s equipes classees)", os.path.abspath(lb_path), len(leaderboard))
    logger.info("  history     = %s (%s equipes)", os.path.abspath(hist_path), len(history))


if __name__ == "__main__":
    main()
