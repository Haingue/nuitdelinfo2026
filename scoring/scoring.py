#!/usr/bin/env python3
"""
TPS Challenge — Calculateur de score (batch).

S'exécute via GitHub Actions (schedule 15 min) dans Haingue/nuitdelinfo2026.
Pour chaque équipe inscrite (issues du repo), interroge les APIs SonarCloud
et GitHub, applique le barème officiel et produit data/leaderboard.json.

Barème (cf. énoncé) :
  A. Qualité finale (60) : gate 20 + maintenabilité 15 + sécurité 10 + couverture 10 + supply chain 5
  B. Kaizen (40) : pente 20 + résilience 10 + heijunka 10
  C. Bonus/malus : +5 / +3 / -5 / -10

Usage :
  python scoring.py --org Haingue --repo nuitdelinfo2026
Variables d'environnement :
  GITHUB_TOKEN   : PAT avec accès public_repo (lecture issues + repos)
  SONAR_TOKEN    : token SonarCloud lecture
  IDENTITY_SALT  : sel secret de l'empreinte d'identité
  WINDOW_START   : ISO datetime d'ouverture de la nuit (obligatoire)
  WINDOW_END     : ISO datetime de clôture de la nuit (optionnel, borne haute)
  SCORING_LOG_LEVEL : INFO par défaut, DEBUG pour les détails techniques
"""

import argparse
import glob
import hashlib
import io
import json
import logging
import math
import os
import sys
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import requests
import yaml

GITHUB_API = "https://api.github.com"
SONAR_API = "https://sonarcloud.io/api"
SCORING_VERSION = 4
logger = logging.getLogger(__name__)

# Notes Sonar -> points
MAINTENABILITY_POINTS = {"A": 15, "B": 10, "C": 5, "D": 0, "E": 0}
SECURITY_POINTS = {"A": 10, "B": 6, "C": 3, "D": 0, "E": 0}
COVERAGE_TARGET = 60.0          # % pour les 10 pts (proportionnel en dessous)
MIN_COMMITS = 20                # seuil d'éligibilité trajectoire
PENTE_MAX_POINTS = 20.0         # plafond de la pente
PENTE_WEIGHTS = {               # répartition des 20 pts par critère de progression
    "qualite": 8.0,             # composante qualité globale (gate, ratings, ...)
    "couverture": 4.0,          # points de couverture gagnés (base COVERAGE_TARGET)
    "dette": 3.0,               # dette technique (sqale_index) réduite, en relatif
    "code_smells": 3.0,         # code smells éliminés, en relatif
    "lignes": 2.0,              # lignes de code ajoutées (croissance ncloc)
}
PENTE_QUALITY_GAIN_FULL = 30.0  # gain de qualite donnant les 8 pts "qualite"
PENTE_LINES_FULL = 1000.0       # lignes ajoutées donnant les 2 pts "lignes"


def configure_logging() -> None:
    level_name = os.environ.get("SCORING_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, None)
    if not isinstance(level, int):
        raise ValueError(
            f"SCORING_LOG_LEVEL invalide : {level_name}; utilisez INFO ou DEBUG."
        )
    logging.basicConfig(level=level,
                        format="%(asctime)s %(levelname)s %(message)s")


def gh_get(url: str, token: str, **params) -> requests.Response:
    logger.debug("GitHub GET %s params=%s", url, params)
    r = requests.get(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }, params=params, timeout=30)
    logger.debug("GitHub HTTP %s pour %s", r.status_code, url)
    if r.status_code == 403:  # rate limit : backoff simple
        delay = int(r.headers.get("Retry-After", 60))
        logger.warning("GitHub 403 pour %s : nouvelle tentative dans %s s", url, delay)
        time.sleep(delay)
        return gh_get(url, token, **params)
    return r


def sonar_get(path: str, token: str, **params) -> requests.Response:
    logger.debug("SonarCloud GET %s%s params=%s", SONAR_API, path, params)
    response = requests.get(f"{SONAR_API}{path}", auth=(token, ""),
                            params=params, timeout=30)
    logger.debug("SonarCloud HTTP %s pour %s%s", response.status_code, SONAR_API, path)
    return response


# ----------------------------------------------------------------------
# Équipe inscrite : issue d'inscription sur le repo du défi
# ----------------------------------------------------------------------
@dataclass
class Team:
    name: str
    repo_full: str            # "owner/repo"
    sonar_org: str           # clé SonarCloud déclarée à l'inscription
    issue_number: int
    manual_adjustments: dict = field(default_factory=dict)  # bonus/penalty saisis à la main

    @property
    def project_key(self) -> str:
        owner, name = self.repo_full.split("/")
        return f"{owner}_{name}"
    # NB : sonar_org ne peut PAS être dérivée du owner GitHub (SonarCloud
    # base la clé sur le display name à l'import) : elle vient de teams/<slug>.yml.


def load_teams(teams_dir: str = "teams") -> list[Team]:
    """Lit les fichiers d'équipe générés par le workflow d'inscription.

    Une seule source de vérité, versionée dans Git : teams/<team>.yml
    (team-name, repo, identity-hash). L'issue d'inscription n'est qu'un
    point d'entrée, le batch n'en dépend plus.
    """
    import glob

    logger.info("Chargement des equipes depuis %s", os.path.abspath(teams_dir))
    teams = []
    for path in glob.glob(f"{teams_dir}/*.yml"):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not data or "team-name" not in data:
            print(f"[warn] {path} invalide, ignoré", file=sys.stderr)
            continue
        teams.append(Team(data["team-name"], data["repo"],
                          data.get("sonar-org", ""), issue_number=0,
                          manual_adjustments=data.get("manual-adjustments", {})))
        logger.debug("Equipe chargee : %s | https://github.com/%s | Sonar org=%s | ajustements manuels=%s | fichier=%s",
                    teams[-1].name, teams[-1].repo_full, teams[-1].sonar_org,
                    teams[-1].manual_adjustments, path)
    logger.info("%s equipe(s) chargee(s)", len(teams))
    if not teams:
        logger.warning("Aucune equipe trouvee : verifier le dossier teams et le repertoire courant")
    return teams


# ----------------------------------------------------------------------
# Identité : SHA-256(repository_id + team-name + SEL)
# ----------------------------------------------------------------------
def expected_identity_hash(team: Team, repo_id: int, salt: str) -> str:
    raw = f"{repo_id}{team.name}{salt}".encode()
    return hashlib.sha256(raw).hexdigest()


def check_identity(team: Team, token: str, salt: str) -> dict:
    r = gh_get(f"{GITHUB_API}/repos/{team.repo_full}", token)
    if r.status_code != 200:
        return {"ok": False, "reason": f"repo illisible ({r.status_code})"}
    info = r.json()
    if info.get("visibility") != "public":
        return {"ok": False, "reason": "repo non public"}
    return {"ok": True,
            "expected_hash": expected_identity_hash(team, info["id"], salt),
            "repo_id": info["id"],
            "created_at": info.get("created_at")}


# ----------------------------------------------------------------------
# Données qualité : SonarCloud
# ----------------------------------------------------------------------
def fetch_gate_current(team: Team, token: str) -> bool:
    r = sonar_get("/qualitygates/project_status", token,
                  projectKey=team.project_key, organization=team.sonar_org,
                  branch="main")
    if r.status_code != 200:
        logger.warning("[%s] Quality Gate indisponible : HTTP %s",
                       team.repo_full, r.status_code)
        return False
    status = r.json().get("projectStatus", {}).get("status")
    logger.debug("[%s] Quality Gate : %s", team.repo_full, status or "indisponible")
    return status == "OK"


def fetch_quality_measures(team: Team, token: str) -> dict:
    r = sonar_get("/measures/component", token,
                  component=team.project_key, organization=team.sonar_org,
                  branch="main",
                  metricKeys="security_rating,sqale_rating,coverage,sqale_index,"
                             "sqale_debt_ratio,code_smells,ncloc")
    if r.status_code != 200:
        logger.warning("[%s] Mesures Sonar indisponibles : HTTP %s", team.repo_full, r.status_code)
        return {}
    return {m["metric"]: m.get("value")
            for m in r.json().get("component", {}).get("measures", [])}


# ----------------------------------------------------------------------
# Données rythme : GitHub (commits + runs CI)
# ----------------------------------------------------------------------
def fetch_commits(team: Team, token: str, since: datetime,
                  until: Optional[datetime] = None) -> list[dict]:
    commits, page = [], 1
    while True:
        params = {"since": since.isoformat(), "per_page": 100, "page": page}
        if until is not None:
            params["until"] = until.isoformat()
        r = gh_get(f"{GITHUB_API}/repos/{team.repo_full}/commits", token, **params)
        if r.status_code != 200 or not r.json():
            break
        commits.extend(r.json())
        if len(r.json()) < 100:
            break
        page += 1
    return commits


def parse_window_start(value: Optional[str]) -> datetime:
    if not value:
        raise ValueError(
            "WINDOW_START absent : définissez la variable de dépôt à la date/heure "
            "de début du défi (ISO 8601 avec fuseau, par ex. 2026-11-05T20:00:00+01:00)."
        )
    window_start = datetime.fromisoformat(value)
    if window_start.tzinfo is None:
        raise ValueError("WINDOW_START doit inclure un fuseau horaire ISO 8601.")
    return window_start


def parse_window_end(value: Optional[str]) -> Optional[datetime]:
    """WINDOW_END est optionnel : None = aucune borne de fin."""
    if not value:
        return None
    window_end = datetime.fromisoformat(value)
    if window_end.tzinfo is None:
        raise ValueError("WINDOW_END doit inclure un fuseau horaire ISO 8601.")
    return window_end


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
# Barème
# ----------------------------------------------------------------------
@dataclass
class Score:
    quality: float = 0.0
    pente: float = 0.0
    resilience: float = 0.0
    heijunka: float = 0.0
    bonus: float = 0.0
    total: float = 0.0
    eligible: bool = False


def heijunka_score(commit_times: list[datetime]) -> float:
    """10 pts : entropie de Shannon de la distribution horaire des commits.

    ~10 = commits répartis (max entropie) ; ~0 = rush final.
    """
    if not commit_times:
        return 0.0
    buckets: dict[int, int] = {}
    for t in commit_times:
        buckets[t.hour] = buckets.get(t.hour, 0) + 1
    total = sum(buckets.values())
    entropy = -sum((n / total) * math.log2(n / total)
                   for n in buckets.values())
    max_entropy = math.log2(len(buckets)) or 1.0
    return round(10 * entropy / max_entropy, 2)


def sonar_rating_letter(value) -> Optional[str]:
    """Normalise un rating SonarCloud (A-E ou valeur API 1.0-5.0)."""
    if value is None:
        return None
    text = str(value).strip().upper()
    if text in {"A", "B", "C", "D", "E"}:
        return text
    try:
        numeric_rating = float(text)
    except (TypeError, ValueError, OverflowError):
        return None
    if not numeric_rating.is_integer():
        return None
    rating = int(numeric_rating)
    return {1: "A", 2: "B", 3: "C", 4: "D", 5: "E"}.get(rating)


def numeric_measure(value) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def quality_breakdown(measures: dict, gate_current: bool,
                      crit: int, high: int) -> dict:
    maintainability_rating = sonar_rating_letter(
        measures.get("sqale_rating") or measures.get("maintainability_rating")
    )
    security_rating = sonar_rating_letter(measures.get("security_rating"))
    coverage = numeric_measure(measures.get("coverage"))
    coverage_points = (round(min(max(coverage / COVERAGE_TARGET, 0), 1) * 10, 2)
                       if coverage is not None else 0)
    return {
        "gate": 20 if gate_current else 0,
        "maintainability": MAINTENABILITY_POINTS.get(maintainability_rating, 0),
        "maintainability_rating": maintainability_rating,
        "security": SECURITY_POINTS.get(security_rating, 0),
        "security_rating": security_rating,
        "coverage": coverage_points,
        "coverage_percent": coverage,
        "technical_debt_minutes": numeric_measure(measures.get("sqale_index")),
        "technical_debt_ratio_percent": numeric_measure(measures.get("sqale_debt_ratio")),
        "code_smells": numeric_measure(measures.get("code_smells")),
        "lines_of_code": numeric_measure(measures.get("ncloc")),
        "supply_chain": 5 if crit == 0 and high == 0 else 0,
    }


def _progression_ratio(current, reference, full_scale: float) -> float:
    """Progression 0..1 d'une métrique croissante (current vs reference)."""
    if current is None or reference is None:
        return 0.0
    return min(max((current - reference) / full_scale, 0.0), 1.0)


def _reduction_ratio(current, reference) -> float:
    """Réduction relative 0..1 d'une métrique à faire baisser (dette, smells)."""
    if current is None or reference is None or reference <= 0:
        return 0.0
    return min(max((reference - current) / reference, 0.0), 1.0)


def pente_score(archive: list[dict], current: dict) -> float:
    """20 pts : progression multi-critères depuis le premier snapshot où
    Sonar avait réellement des mesures (premier vrai scan).

    Chaque critère contribue au prorata de sa progression, capé à son poids
    (PENTE_WEIGHTS) : qualite 8, couverture 4, dette technique 3,
    code smells 3, lignes ajoutées 2. Les snapshots archivés dès
    l'inscription, avant toute analyse Sonar (sonar_ok absent), sont ignorés
    comme référence : la pente récompense la progression mesurée, pas le
    moment de l'inscription. Tant qu'aucun vrai scan n'est archivé, la pente
    est nulle. Un critère absent du snapshot de référence ou de la mesure
    courante contribue 0.
    """
    reference = next((snap for snap in archive if snap.get("sonar_ok")), None)
    if reference is None:
        return 0.0
    points = 0.0
    points += PENTE_WEIGHTS["qualite"] * _progression_ratio(
        current.get("qualite"), reference.get("qualite"), PENTE_QUALITY_GAIN_FULL)
    points += PENTE_WEIGHTS["couverture"] * _progression_ratio(
        current.get("couverture"), reference.get("couverture"), COVERAGE_TARGET)
    points += PENTE_WEIGHTS["dette"] * _reduction_ratio(
        current.get("dette"), reference.get("dette"))
    points += PENTE_WEIGHTS["code_smells"] * _reduction_ratio(
        current.get("code_smells"), reference.get("code_smells"))
    points += PENTE_WEIGHTS["lignes"] * _progression_ratio(
        current.get("lignes"), reference.get("lignes"), PENTE_LINES_FULL)
    return round(min(points, PENTE_MAX_POINTS), 2)


def score_team(team: Team, cfg) -> tuple[Score, dict]:
    logger.debug("Debut scoring : %s | https://github.com/%s | projet Sonar=%s | org=%s",
                team.name, team.repo_full, team.project_key, team.sonar_org)
    s = Score()

    # --- Identité & éligibilité -------------------------------------
    ident = check_identity(team, cfg.gh_token, cfg.salt)
    if not ident["ok"]:
        logger.warning("[%s] Evaluation interrompue : %s", team.repo_full, ident["reason"])
        return s, {"error": ident["reason"]}

    # --- A. Qualité finale (60) --------------------------------------
    measures = fetch_quality_measures(team, cfg.sonar_token)
    gate_current = fetch_gate_current(team, cfg.sonar_token)
    tests = fetch_test_result(team, cfg.gh_token)
    # Supply chain (5) : lu depuis l'artefact Trivy du dernier run
    crit, high = fetch_dependency_vulns(team, cfg.gh_token)
    quality = quality_breakdown(measures, gate_current, crit, high)
    s.quality = round(sum(quality[key] for key in
                          ("gate", "maintainability", "security", "coverage", "supply_chain")), 2)
    quality["total"] = s.quality
    logger.debug("[%s] Qualite=%s/60 | détail=%s | tests CI=%s | Trivy CRITICAL=%s HIGH=%s",
                team.repo_full, s.quality, quality, tests["status"], crit, high)

    # --- B. Kaizen (40) ----------------------------------------------
    # Pente (20) : trajectoire multi-critères. scores-history.json archive
    # un snapshot complet par batch (ts + sous-scores + métriques brutes) ->
    # sert aussi au graphique de progression. La référence est le premier
    # snapshot où Sonar avait réellement des mesures (voir pente_score).
    archive = [snapshot for snapshot in cfg.history_archive.get(team.name, [])
               if snapshot.get("scoring_version") == SCORING_VERSION]
    current_metrics = {
        "qualite": s.quality,
        "couverture": quality["coverage_percent"],
        "dette": quality["technical_debt_minutes"],
        "code_smells": quality["code_smells"],
        "lignes": quality["lines_of_code"],
    }
    s.pente = pente_score(archive, current_metrics)

    # Résilience (10) : runs rouges repassés au vert (2.5 pts par redressement)
    runs = sorted(fetch_workflow_runs(team, cfg.gh_token),
                  key=lambda r: r["created_at"])
    red, recoveries = 0, 0
    for run in runs:
        if run["conclusion"] == "failure": # TODO: check the test job result instead of the global result ?
            red += 1
        else:
            if red:
                recoveries += 1
            red = 0
    s.resilience = min(recoveries * 2.5, 10)

    # Heijunka (10)
    window_end = getattr(cfg, "window_end", None)
    commits = fetch_commits(team, cfg.gh_token, cfg.window_start, until=window_end)
    if window_end is not None:
        # borne locale de secours : l'API filtre sur `until`, on re-vérifie ici
        commits = [c for c in commits
                   if datetime.fromisoformat(c["commit"]["author"]["date"].replace("Z", "+00:00")) <= window_end]
    logger.debug("[%s] Depuis %s%s : %s commits | %s runs CI examines | %s redressements | %s snapshots archives",
                team.repo_full, cfg.window_start.isoformat(),
                f" jusqu'a {window_end.isoformat()}" if window_end else "",
                len(commits), len(runs), recoveries, len(archive))
    times = [datetime.fromisoformat(c["commit"]["author"]["date"].replace("Z", "+00:00"))
             for c in commits]
    s.heijunka = heijunka_score(times)

    # --- C. Bonus / malus --------------------------------------------
    if red == 0 and not any(r["conclusion"] == "failure" for r in runs):
        s.bonus += 5    # jamais resté rouge sur la fenêtre analysée
    if len(archive) >= 2 and archive[-1]["total"] < archive[-2]["total"]:
        s.bonus -= 5    # dernier batch en régression
    if not gate_current:
        s.bonus -= 10   # gate rouge à la livraison

    # --- C2. Ajustements manuels (depuis teams/<equipe>.yml) ---------
    manual = team.manual_adjustments or {}
    manual_bonus = manual.get("bonus", []) or []
    manual_penalty = manual.get("penalty", []) or []
    manual_total = round(
        sum(float(b.get("value", 0)) for b in manual_bonus)
        + sum(float(p.get("value", 0)) for p in manual_penalty),
        2,
    )
    if manual_total:
        logger.info("[%s] Ajustements manuels : %s (bonus=%s, malus=%s)",
                    team.repo_full, manual_total,
                    manual_bonus, manual_penalty)

    s.total = round(s.quality + s.pente + s.resilience + s.heijunka + s.bonus + manual_total, 2)
    s.eligible = len(commits) >= MIN_COMMITS and gate_current
    logger.info("[%s] Score final %s : total=%s | qualité=%s pente=%s résilience=%s heijunka=%s bonus=%s manuel=%s | eligible=%s (commits=%s/%s, gate=%s)",
                team.repo_full, team.name, s.total, s.quality, s.pente, s.resilience,
                s.heijunka, s.bonus, manual_total, s.eligible, len(commits), MIN_COMMITS, gate_current)

    return s, {"measures": measures, "sonar_ok": bool(measures),
               "progression": current_metrics,
               "commits": len(commits),
               "window_start": cfg.window_start.isoformat(),
               "recoveries": recoveries, "identity": ident,
               "tests": tests, "quality_breakdown": quality,
               "supply_chain": {"critical": crit, "high": high},
               "manual_adjustments": {
                   "bonus": manual_bonus,
                   "penalty": manual_penalty,
                   "total": manual_total,
               }}


def fetch_test_result(team: Team, token: str) -> dict:
    """Lit le résultat Python/Java/Node du dernier run terminé sur main."""
    unavailable = {"status": "unavailable", "detected": 0, "failed": 0,
                   "failed_tests": 0, "frameworks": ""}
    try:
        runs = [run for run in fetch_workflow_runs(team, token)
                if run.get("head_branch") == "main"]
        if not runs:
            return unavailable
        latest = max(runs, key=lambda run: run["created_at"])
        response = gh_get(
            f"{GITHUB_API}/repos/{team.repo_full}/actions/runs/{latest['id']}/artifacts",
            token, per_page=100,
        )
        response.raise_for_status()
        artifact = next((entry for entry in response.json().get("artifacts", [])
                         if entry.get("name") == "test-results"
                         and not entry.get("expired", False)), None)
        if artifact is None:
            return unavailable
        response = gh_get(
            f"{GITHUB_API}/repos/{team.repo_full}/actions/artifacts/{artifact['id']}/zip",
            token,
        )
        response.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            result = json.loads(archive.read("test-results.json"))
        if result.get("status") not in {"passed", "failed", "not_found"}:
            return unavailable
        return {"status": result["status"],
                "detected": int(result.get("detected", 0)),
                "failed": int(result.get("failed", 0)),
                "failed_tests": int(result.get("failed_tests", 0)),
                "frameworks": str(result.get("frameworks", ""))}
    except (requests.RequestException, zipfile.BadZipFile, KeyError,
            ValueError, TypeError, AttributeError) as error:
        logger.warning("[%s] Résultat des tests indisponible : %s",
                       team.repo_full, type(error).__name__)
        return unavailable


def fetch_dependency_vulns(team: Team, token: str) -> tuple[int, int]:
    """Lit Trivy sur le dernier run termine de main, meme si Sonar echoue.

    Un rapport absent, invalide ou aux versions non resolues vaut (-1, -1).
    """
    try:
        runs = [run for run in fetch_workflow_runs(team, token)
                if run.get("head_branch") == "main"]
        if not runs:
            logger.warning("[%s] Trivy indisponible : aucun run termine sur main", team.repo_full)
            return (-1, -1)
        latest = max(runs, key=lambda run: run["created_at"])
        logger.debug("[%s] Run Trivy selectionne : https://github.com/%s/actions/runs/%s (date=%s)",
                    team.repo_full, team.repo_full, latest["id"], latest["created_at"])
        response = gh_get(
            f"{GITHUB_API}/repos/{team.repo_full}/actions/runs/{latest['id']}/artifacts",
            token, per_page=100,
        )
        response.raise_for_status()
        artifact = next((entry for entry in response.json().get("artifacts", [])
                         if entry.get("name") == "trivy-report"
                         and not entry.get("expired", False)), None)
        if artifact is None:
            logger.warning("[%s] Trivy indisponible : artefact absent ou expire sur le run %s",
                           team.repo_full, latest["id"])
            return (-1, -1)
        logger.debug("[%s] Telechargement artefact trivy-report id=%s", team.repo_full, artifact["id"])
        response = gh_get(
            f"{GITHUB_API}/repos/{team.repo_full}/actions/artifacts/{artifact['id']}/zip",
            token,
        )
        response.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            report = json.loads(archive.read("trivy-report.json"))
        results = report["Results"]
        if not isinstance(results, list):
            logger.warning("[%s] Trivy invalide : Results n'est pas une liste", team.repo_full)
            return (-1, -1)
        critical, high = 0, 0
        for result in results:
            if result.get("Class") == "lang-pkgs" and any(
                not package.get("Version")
                for package in result.get("Packages", [])
            ):
                logger.warning("[%s] Trivy incomplet : versions non resolues pour %s, aucun point supply chain",
                               team.repo_full, result.get("Target", "cible inconnue"))
                return (-1, -1)
            for vulnerability in result.get("Vulnerabilities", []):
                critical += vulnerability.get("Severity") == "CRITICAL"
                high += vulnerability.get("Severity") == "HIGH"
            logger.debug("[%s] Trivy : CRITICAL=%s HIGH=%s", team.repo_full, critical, high)
        return critical, high
    except (requests.RequestException, zipfile.BadZipFile, KeyError,
            ValueError, TypeError, AttributeError) as error:
        logger.warning("[%s] Trivy indisponible : %s", team.repo_full, type(error).__name__)
        return (-1, -1)


# ----------------------------------------------------------------------
# Main : batch -> data/leaderboard.json
# NB : la pente nécessite un archivage run après run. Chaque exécution
# lit data/scores-history.json (commit par l'Action) et y ajoute le
# score partiel courant : ainsi la trajectoire se construit toutes les
# 15 min même si l'API Sonar ne donne qu'un instantané.
# ----------------------------------------------------------------------
def main() -> None:
    configure_logging()
    p = argparse.ArgumentParser()
    p.add_argument("--org", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--window-start", default=os.environ.get("WINDOW_START"))
    p.add_argument("--window-end", default=os.environ.get("WINDOW_END"))
    args = p.parse_args()
    logger.info("Batch demarre | depot du defi=https://github.com/%s/%s | cwd=%s",
                args.org, args.repo, os.getcwd())
    cfg = argparse.Namespace(
        gh_token=os.environ["GITHUB_TOKEN"],
        sonar_token=os.environ["SONAR_TOKEN"],
        salt=os.environ["IDENTITY_SALT"],
        window_start=parse_window_start(args.window_start),
        window_end=parse_window_end(args.window_end),
        history_archive={},
    )
    logger.info("Debut de la fenetre de scoring : %s", cfg.window_start.isoformat())

    # Historique des scores partiels accumulés au fil des batches
    try:
        with open("data/scores-history.json", encoding="utf-8") as f:
            cfg.history_archive = {k: v for k, v in json.load(f).items()}
        logger.info("Historique charge : %s equipes", len(cfg.history_archive))
    except FileNotFoundError:
        logger.info("Aucun historique precedent : premier snapshot de progression")

    teams = load_teams("teams")
    leaderboard = []
    for team in teams:
        try:
            score, details = score_team(team, cfg)
            # archive la trajectoire pour la pente + le suivi détaillé par équipe
            manual_total = details.get("manual_adjustments", {}).get("total", 0) if "error" not in details else 0
            if "error" not in details:
                snapshot = {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "scoring_version": SCORING_VERSION,
                    "sonar_ok": details.get("sonar_ok", False),
                    "total": score.total,
                    "qualite": score.quality,
                    "pente": score.pente,
                    "resilience": score.resilience,
                    "heijunka": score.heijunka,
                    "bonus_malus": score.bonus,
                    "manual_adjustment": manual_total,
                }
                # métriques brutes de progression (référence du prochain batch)
                snapshot.update(details.get("progression", {}))
                cfg.history_archive.setdefault(team.name, []).append(snapshot)
            leaderboard.append({
                "team": team.name,
                "repo": team.repo_full,
                "score": score.total,
                "breakdown": {
                    "qualite": score.quality,
                    "pente": score.pente,
                    "resilience": score.resilience,
                    "heijunka": score.heijunka,
                    "bonus_malus": score.bonus,
                    "manual_adjustment": manual_total,
                },
                "manual_adjustments": details.get("manual_adjustments", {"bonus": [], "penalty": [], "total": 0}) if "error" not in details else {"bonus": [], "penalty": [], "total": 0},
                "eligible": score.eligible,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "details": details,
            })
        except Exception as e:  # une équipe ne casse jamais le batch
            logger.error("Echec scoring pour %s | https://github.com/%s | erreur=%s",
                         team.name, team.repo_full, type(e).__name__)
            leaderboard.append({"team": team.name, "error": str(e)})

    leaderboard.sort(key=lambda e: e.get("score", -999), reverse=True)
    for rank, e in enumerate(leaderboard, 1):
        e["rank"] = rank

    os.makedirs("data", exist_ok=True)
    with open("data/leaderboard.json", "w", encoding="utf-8") as f:
        json.dump(leaderboard, f, ensure_ascii=False, indent=2)
    with open("data/scores-history.json", "w", encoding="utf-8") as f:
        json.dump(cfg.history_archive, f, ensure_ascii=False, indent=2)
    logger.info("Batch termine : %s equipes | classement=%s | historique=%s",
                len(leaderboard), os.path.abspath("data/leaderboard.json"),
                os.path.abspath("data/scores-history.json"))


if __name__ == "__main__":
    main()