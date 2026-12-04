import io
import json
import unittest
import zipfile
from argparse import Namespace
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import requests

import scoring


class LoggingTests(unittest.TestCase):
    def test_api_logs_show_urls_and_status_without_credentials(self):
        response = Mock(status_code=200)
        response.url = 'https://storage.example/report?signature=secret-signature'
        with patch.object(scoring.requests, 'get', return_value=response), \
            self.assertLogs(scoring.logger, level='DEBUG') as logs:
            scoring.gh_get('https://api.github.com/repos/owner/repo', 'github-secret')
            scoring.sonar_get('/measures/component', 'sonar-secret', component='owner_repo')
        output = '\n'.join(logs.output)
        self.assertIn('https://api.github.com/repos/owner/repo', output)
        self.assertIn('https://sonarcloud.io/api/measures/component', output)
        self.assertIn('owner_repo', output)
        self.assertIn('HTTP 200', output)
        for secret in ('github-secret', 'sonar-secret', 'secret-signature'):
            self.assertNotIn(secret, output)


class WindowStartTests(unittest.TestCase):
    def test_requires_window_start(self):
        with self.assertRaisesRegex(ValueError, 'WINDOW_START absent'):
            scoring.parse_window_start(None)
        with self.assertRaisesRegex(ValueError, 'WINDOW_START absent'):
            scoring.parse_window_start('')

    def test_requires_timezone(self):
        with self.assertRaisesRegex(ValueError, 'fuseau horaire'):
            scoring.parse_window_start('2026-11-05T20:00:00')

    def test_parses_iso8601_window_start(self):
        result = scoring.parse_window_start('2026-11-05T20:00:00+01:00')
        self.assertEqual(result.isoformat(), '2026-11-05T20:00:00+01:00')


class LoggingConfigurationTests(unittest.TestCase):
    def test_info_is_the_default_log_level(self):
        with patch.dict('os.environ', {}, clear=True), \
                patch.object(scoring.logging, 'basicConfig') as basic_config:
            scoring.configure_logging()
        self.assertEqual(basic_config.call_args.kwargs['level'], scoring.logging.INFO)

    def test_debug_can_be_enabled_with_environment_variable(self):
        with patch.dict('os.environ', {'SCORING_LOG_LEVEL': 'debug'}), \
                patch.object(scoring.logging, 'basicConfig') as basic_config:
            scoring.configure_logging()
        self.assertEqual(basic_config.call_args.kwargs['level'], scoring.logging.DEBUG)

    def test_rejects_unknown_log_level(self):
        with patch.dict('os.environ', {'SCORING_LOG_LEVEL': 'TRACE'}):
            with self.assertRaisesRegex(ValueError, 'SCORING_LOG_LEVEL invalide'):
                scoring.configure_logging()


class DependencyVulnsTests(unittest.TestCase):
    def setUp(self):
        self.team = scoring.Team('Test', 'owner/repo', 'org', 0)
        self.runs = [
            {'id': 1, 'created_at': '2026-10-30T12:00:00Z', 'head_branch': 'main', 'conclusion': 'success'},
            {'id': 2, 'created_at': '2026-10-30T13:00:00Z', 'head_branch': 'main', 'conclusion': 'failure'},
            {'id': 3, 'created_at': '2026-10-30T14:00:00Z', 'head_branch': 'feature', 'conclusion': 'success'},
        ]

    def fetch(self, report, artifacts=None):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('trivy-report.json', json.dumps(report))
        listing = Mock()
        listing.json.return_value = {'artifacts': artifacts if artifacts is not None
                                     else [{'id': 42, 'name': 'trivy-report',
                                            'expired': False}]}
        download = Mock(content=buffer.getvalue())
        with patch.object(scoring, 'fetch_workflow_runs', return_value=self.runs), \
                patch.object(scoring, 'gh_get', side_effect=[listing, download]) as get:
            counts = scoring.fetch_dependency_vulns(self.team, 'token')
        return counts, get

    def test_counts_latest_main_report_even_when_sonar_failed(self):
        counts, get = self.fetch({'Results': [{'Vulnerabilities': [
            {'Severity': 'CRITICAL'}, {'Severity': 'HIGH'},
            {'Severity': 'HIGH'}, {'Severity': 'LOW'},
        ]}]})
        self.assertEqual(counts, (1, 2))
        self.assertIn('/runs/2/artifacts', get.call_args_list[0].args[0])
        self.assertIn('/artifacts/42/zip', get.call_args_list[1].args[0])

    def test_clean_report(self):
        counts, _ = self.fetch({'Results': [{'Class': 'lang-pkgs', 'Packages': [
            {'Name': 'library', 'Version': '1.0'},
        ]}]})
        self.assertEqual(counts, (0, 0))

    def test_unresolved_versions_are_not_a_clean_scan(self):
        counts, _ = self.fetch({'Results': [{'Class': 'lang-pkgs', 'Packages': [
            {'Name': 'org.springframework.boot:spring-boot-starter-web'},
        ]}]})
        self.assertEqual(counts, (-1, -1))

    def test_missing_and_expired_artifacts(self):
        for artifacts in ([], [{'id': 42, 'name': 'trivy-report', 'expired': True}]):
            with self.subTest(artifacts=artifacts):
                counts, get = self.fetch({'Results': []}, artifacts)
                self.assertEqual(counts, (-1, -1))
                self.assertEqual(get.call_count, 1)

    def test_missing_results(self):
        counts, _ = self.fetch({})
        self.assertEqual(counts, (-1, -1))

    def test_no_runs(self):
        self.runs = []
        counts, get = self.fetch({'Results': []})
        self.assertEqual(counts, (-1, -1))
        get.assert_not_called()

    def test_download_errors(self):
        for response in (Mock(content=b'not a zip'),
                         Mock(raise_for_status=Mock(side_effect=requests.HTTPError('403')))):
            with self.subTest(response=response):
                listing = Mock()
                listing.json.return_value = {'artifacts': [
                    {'id': 42, 'name': 'trivy-report', 'expired': False},
                ]}
                with patch.object(scoring, 'fetch_workflow_runs', return_value=self.runs), \
                        patch.object(scoring, 'gh_get', side_effect=[listing, response]):
                    self.assertEqual(scoring.fetch_dependency_vulns(self.team, 'token'),
                                     (-1, -1))


class TestSuiteResultsTests(unittest.TestCase):
    def setUp(self):
        self.team = scoring.Team('Test', 'owner/repo', 'org', 0)
        self.run = {'id': 8, 'created_at': '2026-10-30T14:00:00Z',
                    'head_branch': 'main', 'conclusion': 'failure'}

    def fetch(self, result, artifacts=None):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('test-results.json', json.dumps(result))
        listing = Mock()
        listing.json.return_value = {'artifacts': artifacts if artifacts is not None
                                     else [{'id': 42, 'name': 'test-results',
                                            'expired': False}]}
        download = Mock(content=buffer.getvalue())
        with patch.object(scoring, 'fetch_workflow_runs', return_value=[self.run]), \
                patch.object(scoring, 'gh_get', side_effect=[listing, download]):
            return scoring.fetch_test_result(self.team, 'token')

    def test_reads_passed_test_artifact(self):
        result = self.fetch({'status': 'passed', 'detected': 2, 'failed': 0,
                             'frameworks': 'Python, Node (web)'})
        self.assertEqual(result['status'], 'passed')
        self.assertEqual(result['detected'], 2)

    def test_reads_failed_test_artifact(self):
        result = self.fetch({'status': 'failed', 'detected': 1, 'failed': 1,
                             'failed_tests': 3})
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['failed_tests'], 3)

    def test_missing_artifact_is_unavailable(self):
        listing = Mock()
        listing.json.return_value = {'artifacts': []}
        with patch.object(scoring, 'fetch_workflow_runs', return_value=[self.run]), \
                patch.object(scoring, 'gh_get', return_value=listing):
            result = scoring.fetch_test_result(self.team, 'token')
        self.assertEqual(result['status'], 'unavailable')

    def test_sonar_metrics_follow_readme_weights_and_numeric_ratings(self):
        cfg = Namespace(gh_token='token', sonar_token='token', salt='salt',
                        window_start=datetime.now(timezone.utc),
                        history_archive={'Test': [{'qualite': 0, 'total': 0}]})
        measures = {
            'sqale_rating': '1.0',
            'security_rating': '2.0',
            'coverage': '30.0',
            'sqale_index': '120',
            'sqale_debt_ratio': '2.3',
            'code_smells': '7',
        }
        for status in ('passed', 'failed'):
            test_result = {'status': status, 'detected': 1,
                           'failed': 0 if status == 'passed' else 1,
                           'frameworks': 'Python'}
            with self.subTest(status=status), patch.multiple(
                    scoring,
                    check_identity=Mock(return_value={'ok': True}),
                    fetch_quality_measures=Mock(return_value=measures),
                    fetch_gate_current=Mock(return_value=True),
                    fetch_test_result=Mock(return_value=test_result),
                    fetch_dependency_vulns=Mock(return_value=(0, 0)),
                    fetch_workflow_runs=Mock(return_value=[]),
                    fetch_commits=Mock(return_value=[])):
                score, details = scoring.score_team(self.team, cfg)
            self.assertEqual(score.quality, 51)
            self.assertEqual(score.pente, 0)
            self.assertEqual(details['quality_breakdown'], {
                'gate': 20,
                'maintainability': 15,
                'maintainability_rating': 'A',
                'security': 6,
                'security_rating': 'B',
                'coverage': 5,
                'coverage_percent': 30.0,
                'technical_debt_minutes': 120.0,
                'technical_debt_ratio_percent': 2.3,
                'code_smells': 7.0,
                'lines_of_code': None,
                'supply_chain': 5,
                'total': 51,
            })

    def test_quality_breakdown_awards_dependency_points_only_for_clean_scan(self):
        quality = scoring.quality_breakdown({
            'sqale_rating': 'A', 'security_rating': 'A', 'coverage': '75',
        }, True, 0, 0)
        self.assertEqual(quality['coverage'], 10)
        self.assertEqual(quality['supply_chain'], 5)
        self.assertEqual(quality['gate'], 20)

        quality = scoring.quality_breakdown({'sqale_rating': '5.0', 'coverage': 'invalid'},
                                            False, 1, 0)
        self.assertEqual(quality['maintainability'], 0)
        self.assertEqual(quality['coverage'], 0)
        self.assertEqual(quality['supply_chain'], 0)

    def test_sonar_rating_rejects_non_integer_values(self):
        self.assertIsNone(scoring.sonar_rating_letter('2.5'))
        self.assertEqual(scoring.sonar_rating_letter('5.0'), 'E')

    def test_gate_fetch_tolerates_http_errors_without_parsing_body(self):
        response = Mock(status_code=401)
        response.json.side_effect = json.JSONDecodeError('Expecting value', '', 0)
        with patch.object(scoring, 'sonar_get', return_value=response):
            self.assertFalse(scoring.fetch_gate_current(self.team, 'token'))

    def test_workflow_runs_fetch_tolerates_http_errors_without_parsing_body(self):
        response = Mock(status_code=401)
        response.json.side_effect = json.JSONDecodeError('Expecting value', '', 0)
        with patch.object(scoring, 'gh_get', return_value=response):
            self.assertEqual(scoring.fetch_workflow_runs(self.team, 'token'), [])

    def test_quality_fetch_requests_scored_and_technical_debt_metrics(self):
        response = Mock(status_code=200)
        response.json.return_value = {'component': {'measures': []}}
        with patch.object(scoring, 'sonar_get', return_value=response) as get:
            scoring.fetch_quality_measures(self.team, 'token')
        metric_keys = get.call_args.kwargs['metricKeys'].split(',')
        self.assertEqual(set(metric_keys), {
            'security_rating', 'sqale_rating', 'coverage', 'sqale_index',
            'sqale_debt_ratio', 'code_smells', 'ncloc',
        })


class PenteScoreTests(unittest.TestCase):
    def setUp(self):
        self.team = scoring.Team('Test', 'owner/repo', 'org', 0)

    REFERENCE = {'qualite': 30, 'couverture': 10, 'dette': 100,
                 'code_smells': 20, 'lignes': 200, 'sonar_ok': True}

    def test_zero_until_a_real_sonar_scan_is_archived(self):
        archive = [
            {'qualite': 0, 'sonar_ok': False},   # inscription, aucun scan Sonar
            {'qualite': 0, 'sonar_ok': False},
        ]
        current = {'qualite': 45, 'couverture': 50, 'dette': 0,
                   'code_smells': 0, 'lignes': 900}
        self.assertEqual(scoring.pente_score(archive, current), 0.0)

    def test_reference_is_the_first_snapshot_with_real_measures(self):
        archive = [
            {'qualite': 0, 'sonar_ok': False},    # inscription, ignorée
            dict(self.REFERENCE),                 # premier vrai scan
            {'qualite': 45, 'sonar_ok': True},
        ]
        current = {'qualite': 45, 'couverture': 10, 'dette': 100,
                   'code_smells': 20, 'lignes': 200}
        # seule la qualite a progressé : (45-30)/30 * 8 = 4
        self.assertEqual(scoring.pente_score(archive, current), 4.0)

    def test_all_criteria_contribute_with_their_weight(self):
        archive = [dict(self.REFERENCE)]
        current = {'qualite': 60, 'couverture': 40, 'dette': 50,
                   'code_smells': 10, 'lignes': 700}
        # qualite (60-30)/30*8=8 | couv (40-10)/60*4=2 | dette (100-50)/100*3=1.5
        # smells (20-10)/20*3=1.5 | lignes (700-200)/1000*2=1  -> 14
        self.assertEqual(scoring.pente_score(archive, current), 14.0)

    def test_total_is_capped_at_20(self):
        archive = [dict(self.REFERENCE)]
        current = {'qualite': 90, 'couverture': 80, 'dette': 0,
                   'code_smells': 0, 'lignes': 5000}
        self.assertEqual(scoring.pente_score(archive, current), 20.0)

    def test_regression_on_every_criterion_scores_zero(self):
        archive = [dict(self.REFERENCE)]
        current = {'qualite': 10, 'couverture': 5, 'dette': 300,
                   'code_smells': 40, 'lignes': 100}
        self.assertEqual(scoring.pente_score(archive, current), 0.0)

    def test_missing_criterion_contributes_zero(self):
        archive = [dict(self.REFERENCE)]
        current = {'qualite': 60, 'couverture': None, 'dette': None,
                   'code_smells': None, 'lignes': None}
        # seule la qualite : 8 pts
        self.assertEqual(scoring.pente_score(archive, current), 8.0)

    def test_zero_reference_debt_cannot_score(self):
        archive = [{'qualite': 30, 'dette': 0, 'sonar_ok': True}]
        current = {'qualite': 30, 'dette': 0}
        self.assertEqual(scoring.pente_score(archive, current), 0.0)

    def test_score_team_ignores_registration_snapshot_without_scan(self):
        cfg = Namespace(gh_token='token', sonar_token='token', salt='salt',
                        window_start=datetime.now(timezone.utc),
                        history_archive={'Test': [
                            {'scoring_version': scoring.SCORING_VERSION,
                             'qualite': 0, 'total': 0, 'sonar_ok': False},
                            {'scoring_version': scoring.SCORING_VERSION,
                             'qualite': 21, 'total': 21, 'sonar_ok': True,
                             'couverture': 60.0, 'dette': 0.0,
                             'code_smells': 0.0, 'lignes': 500.0},
                        ]})
        measures = {'sqale_rating': '1.0', 'security_rating': '1.0',
                    'coverage': '60.0', 'sqale_index': '0',
                    'code_smells': '0', 'ncloc': '2000'}
        with patch.multiple(
                scoring,
                check_identity=Mock(return_value={'ok': True}),
                fetch_quality_measures=Mock(return_value=measures),
                fetch_gate_current=Mock(return_value=True),
                fetch_test_result=Mock(return_value={'status': 'passed'}),
                fetch_dependency_vulns=Mock(return_value=(0, 0)),
                fetch_workflow_runs=Mock(return_value=[]),
                fetch_commits=Mock(return_value=[])):
            score, details = scoring.score_team(self.team, cfg)
        # qualite = 20+15+10+10+5 = 60
        self.assertEqual(score.quality, 60)
        # qualite (60-21)/30*8=8 (cap) | lignes (2000-500)/1000*2=2 | reste 0
        self.assertEqual(score.pente, 10.0)
        self.assertTrue(details['sonar_ok'])
        self.assertEqual(details['progression'], {
            'qualite': 60, 'couverture': 60.0, 'dette': 0.0,
            'code_smells': 0.0, 'lignes': 2000.0,
        })

    def test_score_team_has_no_pente_before_any_real_scan(self):
        cfg = Namespace(gh_token='token', sonar_token='token', salt='salt',
                        window_start=datetime.now(timezone.utc),
                        history_archive={'Test': [
                            {'scoring_version': scoring.SCORING_VERSION,
                             'qualite': 0, 'total': 0, 'sonar_ok': False},
                        ]})
        measures = {'sqale_rating': '1.0', 'security_rating': '1.0',
                    'coverage': '60.0'}
        with patch.multiple(
                scoring,
                check_identity=Mock(return_value={'ok': True}),
                fetch_quality_measures=Mock(return_value=measures),
                fetch_gate_current=Mock(return_value=True),
                fetch_test_result=Mock(return_value={'status': 'passed'}),
                fetch_dependency_vulns=Mock(return_value=(0, 0)),
                fetch_workflow_runs=Mock(return_value=[]),
                fetch_commits=Mock(return_value=[])):
            score, details = scoring.score_team(self.team, cfg)
        self.assertEqual(score.quality, 60)
        self.assertEqual(score.pente, 0.0)


if __name__ == '__main__':
    unittest.main()