import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from eval_prompt_loop.calibrator import calibrate
from eval_prompt_loop.evaluator import offline_judge, load_judgments
from eval_prompt_loop.llm_client import Client, extract_json
from eval_prompt_loop.prompt_patcher import patch_prompt
from eval_prompt_loop.redactor import redact
from eval_prompt_loop.schema import Pack, ValidationError

ROOT = Path(__file__).resolve().parents[1]
ORAL = 'oral-video-editing-agent'
TECH = 'tech-spec-and-review-agent'


def pack_path(name=ORAL):
    return ROOT / 'packs' / name / 'pack.json'


def cli(*args):
    return subprocess.run([sys.executable, '-m', 'eval_prompt_loop', *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True)


class Contracts(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads(pack_path().read_text())
        self.pack = Pack.parse(self.raw)

    def test_both_packs_validate(self):
        self.assertEqual(Pack.load(pack_path(TECH)).pack_id, TECH)

    def test_bad_weights_anchors_tiers_and_forward_order_are_rejected(self):
        for change in (
            lambda d: d['dimensions'][0].update(weight=1),
            lambda d: d['dimensions'][0]['anchors'].pop('3'),
            lambda d: d['calibration_samples'].pop('medium'),
            lambda d: d['workflow_steps'][-1].update(must_precede=[d['workflow_steps'][0]['step_id']]),
            lambda d: d['dimensions'][0].update(workflow_stage='missing'),
            lambda d: d['dimensions'][0]['signals'].update(forbidden_patterns=['[']),
        ):
            raw = copy.deepcopy(self.raw)
            change(raw)
            with self.subTest(raw=raw['pack_id']), self.assertRaises(ValidationError):
                Pack.parse(raw)

    def test_calibration_pass_and_collapsed_diagnostics(self):
        for name in (ORAL, TECH):
            result = calibrate(Pack.load(pack_path(name)), offline_judge)
            self.assertTrue(result['passed'], result)
            self.assertGreaterEqual(result['spread'], 30)
        collapsed = calibrate(self.pack, lambda p, _: offline_judge(p, '泛泛而谈'))
        self.assertFalse(collapsed['passed'])
        self.assertTrue(collapsed['flat_dimensions'])
        self.assertIn('strict_order', collapsed['failed_checks'])
        self.assertTrue(collapsed['advice'])

    def test_patch_uses_observed_deficits_and_hard_order(self):
        card = offline_judge(self.pack, '加字幕，加音乐。')
        result = patch_prompt(self.pack, {'demo': card})
        self.assertIn(self.pack.hard_constraints[0], result['prompt'])
        self.assertTrue(result['deficits'])
        self.assertIn(result['deficits'][0]['fixes'][0], result['prompt'])
        self.assertIn('→', result['prompt'])

    def test_manual_cards_reject_missing_feedback_and_out_of_range_score(self):
        raw = offline_judge(self.pack, '简单剪一下').as_dict()
        key = self.pack.dimensions[0].id
        for invalid in ({'score': 9}, {'fix_suggestions': []}):
            edited = copy.deepcopy(raw)
            edited['dimensions'][key].update(invalid)
            with self.assertRaises(ValidationError):
                load_judgments(self.pack, {'demo': edited})

    def test_redaction_and_strict_json(self):
        key = 'example-' + 'q' * 20
        for value in ('sk-' + 'm' * 24, 'ghp_' + 'a' * 36, '192.0.2.12', key):
            cleaned = redact('secret=' + value, secrets=[key])
            self.assertNotIn(value, cleaned)
            self.assertEqual(redact(cleaned), cleaned)
        self.assertEqual(redact('API_KEY=${OPENAI_API_KEY}'), 'API_KEY=${OPENAI_API_KEY}')
        self.assertEqual(extract_json('```json\n{"score":3}\n```'), {'score': 3})
        for invalid in ('prefix {"score":3}', '{"x":1,"x":2}', '{"x":NaN}'):
            with self.assertRaises(ValidationError):
                extract_json(invalid)


class Commands(unittest.TestCase):
    def test_offline_both_packs_and_standalone_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for name in (ORAL, TECH):
                out = base / name
                proc = cli('run', '--pack', pack_path(name), '--mode', 'offline', '--out', out)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                data = json.loads((out / 'run_result.json').read_text())
                self.assertTrue(data['calibration']['passed'])
                self.assertGreater(data['average_gain'], 0)
                self.assertEqual(len(data['team']), len(data['pack']['workflow_steps']))
                self.assertGreater(len({row['model'] for row in data['team']}), 1)
                self.assertTrue((out / 'report.html').is_file())
                self.assertTrue((out / 'patched_prompt.md').is_file())
            manual = base / 'cards.json'
            manual.write_text(json.dumps(data['round1']['judgments']))
            patched = base / 'manual.md'
            proc = cli('patch-prompt', '--pack', pack_path(TECH), '--judgments', manual, '--out', patched)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn('工作流', patched.read_text())
            proc = cli('report', '--input', out/'run_result.json', '--out-md', base/'again.md', '--out-html', base/'again.html')
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual((base/'again.html').read_text(), (out/'report.html').read_text())

    def test_failed_gate_does_not_generate_rankings_or_candidate_calls(self):
        from eval_prompt_loop.experiment import run_experiment
        raw = json.loads(pack_path().read_text())
        for sample in raw['calibration_samples'].values():
            sample['content'] = '给所有校准档位同样的回答'
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / 'pack.json'
            source.write_text(json.dumps(raw), encoding='utf-8')
            proc = cli('run', '--pack', source, '--out', base / 'out',
                       '--demo-outputs', pack_path().with_name('demo_outputs.json'))
            self.assertEqual(proc.returncode, 2, proc.stderr)
            out = base / 'out'
            self.assertIn('strict_order', proc.stdout)
            self.assertIn('FAIL', (out / 'calibration.html').read_text())
            self.assertFalse((out / 'run_result.json').exists())
            def no_candidates(*_):
                self.fail('Failed calibration started a candidate run')
            _, result = run_experiment(Pack.parse(raw), mode='offline', judge=offline_judge,
                                       models=['fixture'], generate=no_candidates)
            self.assertIsNone(result)

    def test_manual_report_recomputes_totals_and_escapes_markup(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            out = base / 'demo'
            self.assertEqual(cli('run', '--pack', pack_path(), '--out', out).returncode, 0)
            original = json.loads((out / 'run_result.json').read_text())
            manual = {key: original[key] for key in ('pack', 'calibration', 'round1', 'round2')}
            manual.update(mode='manual', top_model='forged')
            manual['pack']['title'] = '<script>alert(42)</script>'
            first = next(iter(manual['round1']['judgments'].values()))
            first['total'] = 999
            file = base / 'manual.json'
            file.write_text(json.dumps(manual), encoding='utf-8')
            result = cli('report', '--run-data', file, '--out-md', base / 'manual.md',
                         '--out-html', base / 'manual.html')
            self.assertEqual(result.returncode, 0, result.stderr)
            html = (base / 'manual.html').read_text()
            self.assertIn('手工评分', html)
            self.assertIn('&lt;script&gt;alert(42)&lt;/script&gt;', html)
            self.assertNotIn('<script>alert(42)</script>', html)
            self.assertNotIn('999', (base / 'manual.md').read_text())
            self.assertIn(original['top_model'], html)

    def test_init_doctor_list_and_manual_export(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            self.assertEqual(cli('init','--name','custom-pack','--out',out).returncode, 0)
            self.assertEqual(cli('validate','--pack',out/'pack.json').returncode, 0)
            self.assertIn(ORAL, cli('list-packs').stdout)
            self.assertIn('OPENAI_API_KEY', cli('doctor').stdout)
            result = cli('prepare-judge','--pack',pack_path(),'--candidate',out/'pack.json')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('fix_suggestions', result.stdout)

    def test_missing_api_key_fails_without_request(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValidationError, 'OPENAI_API_KEY'):
                Client.from_env()


class ApiWorkflow(unittest.TestCase):
    def test_api_cli_uses_fixed_input_frozen_rubric_and_env_only_auth(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading

        pack = Pack.load(pack_path())
        dummy_key = 'synthetic-test-credential-' + 'q' * 24
        candidate_key = 'alternate-test-credential-' + 'w' * 24
        observations = []
        lock = threading.Lock()

        class Gateway(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                meta = (self.path, self.headers['Authorization'], body)
                with lock:
                    observations.append(meta)
                model, messages = body['model'], body['messages']
                if model == 'judge-fixture':
                    bundle = json.loads(messages[1]['content'])
                    text = bundle['candidate_output']
                    content = json.dumps(offline_judge(pack, text).as_dict(), ensure_ascii=False)
                elif model == 'patch-fixture':
                    content = json.dumps({'suggestions': ['在时间轴上复核每段切换。']})
                else:
                    after = '## 工作流' in messages[0]['content']
                    tier = ('good' if model == 'producer-a' else 'medium') if after else 'poor'
                    leaked = candidate_key if model == 'producer-b' else dummy_key
                    content = pack.calibration_samples[tier].content + '\nopaque ' + leaked
                response = json.dumps({'choices': [{'message': {'content': content}}]}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(response)))
                self.end_headers()
                self.wfile.write(response)

        with ThreadingHTTPServer(('127.0.0.1', 0), Gateway) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with tempfile.TemporaryDirectory() as directory:
                    base = Path(directory)
                    url = f'http://127.0.0.1:{server.server_port}/v1'
                    config = base/'models.json'
                    config.write_text(json.dumps({'models': {
                        'a': {'model': 'producer-a'},
                        'b': {'model': 'producer-b', 'api_key_env': 'OTHER_API_KEY',
                              'base_url_env': 'OTHER_BASE_URL'},
                    }}))
                    with patch.dict(os.environ, {'OPENAI_API_KEY': dummy_key, 'OPENAI_BASE_URL': url,
                                                 'OTHER_API_KEY': candidate_key, 'OTHER_BASE_URL': url,
                                                 'NO_PROXY': '127.0.0.1', 'no_proxy': '127.0.0.1'}):
                        proc = cli('run','--pack',pack_path(),'--mode','api','--models-config',config,
                                   '--judge-model','judge-fixture','--patch-model','patch-fixture',
                                   '--patch-strategy','per-model','--out',base/'out')
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    data = json.loads((base/'out'/'run_result.json').read_text())
                    self.assertEqual(data['mode'], 'api')
                    self.assertEqual(set(data['patches']), {'a', 'b'})
                    self.assertGreater(data['average_gain'], 0)
                    for path in (base/'out').iterdir():
                        self.assertNotIn(dummy_key, path.read_text())
                        self.assertNotIn(candidate_key, path.read_text())
                    self.assertNotIn(dummy_key, proc.stdout + proc.stderr)
                    self.assertNotIn(candidate_key, proc.stdout + proc.stderr)
            finally:
                server.shutdown()
                thread.join()

        generated = [body for path, auth, body in observations if body['model'].startswith('producer-')]
        self.assertEqual(len(generated), 4)
        self.assertTrue(all(path == '/v1/chat/completions' for path, _, _ in observations))
        for _, auth, body in observations:
            self.assertEqual(auth, 'Bearer ' + (candidate_key if body['model'] == 'producer-b' else dummy_key))
        for producer in ('producer-a', 'producer-b'):
            before, after = [body['messages'] for body in generated if body['model'] == producer]
            self.assertEqual(before[0]['content'], pack.baseline_prompt)
            self.assertEqual(before[1], after[1])
            self.assertEqual(json.loads(before[1]['content']), pack.sample_input)
            self.assertIn('严格先后', after[0]['content'])
            self.assertIn('在时间轴上复核每段切换', after[0]['content'])
        judges = [json.loads(body['messages'][1]['content']) for _, _, body in observations
                  if body['model'] == 'judge-fixture']
        self.assertEqual(len(judges), 7)
        self.assertTrue(all(card['rubric'] == judges[0]['rubric'] for card in judges))

    def test_http_error_preserves_status_and_does_not_echo_server_body(self):
        from io import BytesIO
        from urllib.error import HTTPError
        from eval_prompt_loop.llm_client import ApiError

        client = Client('https://example.invalid/v1', 'test-credential', retries=0)
        response = HTTPError('https://example.invalid', 401, 'bad', None, BytesIO(b'SENSITIVE_ERROR'))
        with patch('eval_prompt_loop.llm_client.build_opener') as opener:
            opener.return_value.open.side_effect = response
            with self.assertRaises(ApiError) as error:
                client.complete('fixture', [])
        self.assertIn('401', str(error.exception))
        self.assertNotIn('SENSITIVE_ERROR', str(error.exception))
