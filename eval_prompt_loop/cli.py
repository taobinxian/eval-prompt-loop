"""CLI entry points for local and OpenAI-compatible evaluation."""
import argparse
import json
import os
from pathlib import Path
import sys

from .calibrator import calibrate
from .evaluator import api_judge, judge_bundle, load_judgments, offline_judge
from .experiment import api_generator, demo_generator, import_result, load_candidates, run_experiment
from .llm_client import ApiError, Client
from .prompt_patcher import api_advisor, patch_prompt
from .redactor import redact
from .reporter import failed_calibration_report, html_report, markdown, prompt_markdown
from .schema import Pack, ValidationError, read_json, require, slug

PACKS = Path(__file__).resolve().parents[1] / 'packs'


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def json_text(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n'


def pack_files():
    return sorted(PACKS.glob('*/pack.json'))


def create_parser():
    parser = argparse.ArgumentParser(description='评测校准、提示词补齐与两轮复测')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('doctor', help='检查本地环境')
    sub.add_parser('list-packs', help='查看内置样板')
    init = sub.add_parser('init', help='创建 Rubric 样板')
    init.add_argument('--name', required=True)
    init.add_argument('--out', required=True, type=Path)

    def with_pack(name, help_text):
        command = sub.add_parser(name, help=help_text)
        command.add_argument('--pack', required=True, type=Path)
        return command

    with_pack('validate', '验证 Rubric、工作流与样本')
    for name in ('calibrate', 'run'):
        command = with_pack(name, '三档校准' if name == 'calibrate' else '执行完整两轮对照')
        command.add_argument('--mode', choices=('offline', 'api'), default='offline')
        command.add_argument('--judge-model')
        command.add_argument('--out', type=Path)
        if name == 'calibrate':
            command.add_argument('--min-spread', type=float, default=30)
            command.add_argument('--min-step', type=float, default=10)
        else:
            command.add_argument('--models', help='逗号分隔的模型名称')
            command.add_argument('--models-config', type=Path)
            command.add_argument('--demo-outputs', type=Path)
            command.add_argument('--patch-strategy', choices=('shared', 'per-model'), default='shared')
            command.add_argument('--patch-model', help='API 模式下可选的补齐建议模型')
    prompt = with_pack('patch-prompt', '从手工或外部评审卡补齐提示词')
    prompt.add_argument('--judgments', type=Path, required=True)
    prompt.add_argument('--out', type=Path, required=True)
    prompt.add_argument('--patch-strategy', choices=('shared', 'per-model'), default='shared')
    report = sub.add_parser('report', help='从两轮评分重新生成报告')
    report.add_argument('--input', '--run-data', dest='input', type=Path, required=True)
    report.add_argument('--out-md', type=Path, required=True)
    report.add_argument('--out-html', type=Path, required=True)
    manual = with_pack('prepare-judge', '导出零密钥手工评审包')
    manual.add_argument('--candidate', type=Path, required=True)
    manual.add_argument('--out', type=Path)
    return parser


def save_gate(out, result, pack):
    write(out / 'calibration.json', json_text(result))
    state = 'PASS' if result['passed'] else 'FAIL'
    scores = ' / '.join(f'{tier} {value if value is not None else "—"}' for tier, value in result['scores'].items())
    print(f'Calibration {state} · {scores} · spread {result["spread"] if result["spread"] is not None else "—"}')
    if not result['passed']:
        md, html = failed_calibration_report(pack, result)
        write(out / 'calibration.md', md)
        write(out / 'calibration.html', html)
    for check in result['failed_checks']:
        print(f'- {check}')
    for advice in result['advice']:
        print(f'- {advice}')


def run_command(args):
    states = {name: 'SET' if os.environ.get(name) else 'UNSET' for name in ('OPENAI_API_KEY', 'OPENAI_BASE_URL')}
    secret = os.environ.get('OPENAI_API_KEY')
    secrets = [secret] if secret else []
    if args.command == 'doctor':
        files = pack_files()
        for path in files:
            Pack.load(path)
            require(path.with_name('demo_outputs.json').is_file(), '内置样板缺少离线输出')
        print('Python ' + '.'.join(map(str, sys.version_info[:3])))
        print(f'内置样板 {len(files)} 套')
        for name, state in states.items():
            print(f'{name} {state}')
        return int(sys.version_info < (3, 10) or len(files) < 2)
    if args.command == 'list-packs':
        for path in pack_files():
            pack = Pack.load(path)
            print(f'{pack.pack_id}\t{pack.title}')
        return 0
    if args.command == 'init':
        name = slug(args.name, 'name')
        dest = args.out / 'pack.json'
        require(not dest.exists(), '目标目录已有 pack.json')
        starter = Pack.load(PACKS / 'tech-spec-and-review-agent' / 'pack.json').as_dict()
        starter.update(pack_id=name, title=name,
                       description='新场景脚手架。将示例输入、阶段、锚点和三档样本替换为你的案例。')
        write(dest, json_text(starter))
        print('已创建 pack.json')
        return 0
    if args.command == 'report':
        result = import_result(redact(read_json(args.input), secrets=secrets))
        write(args.out_md, markdown(result.as_dict()))
        write(args.out_html, html_report(result.as_dict()))
        print('已生成 Markdown 与 HTML 报告')
        return 0

    pack = Pack.load(args.pack)
    if args.command == 'validate':
        print('PASS · 工作流、权重、锚点与三档样本有效')
        return 0
    if args.command == 'prepare-judge':
        candidate = args.candidate.read_text(encoding='utf-8')
        bundle = json_text(redact(judge_bundle(pack, candidate), secrets=secrets))
        if args.out:
            write(args.out, bundle)
        else:
            print(bundle, end='')
        return 0
    if args.command == 'patch-prompt':
        cards = load_judgments(pack, read_json(args.judgments))
        patches = ({'shared': patch_prompt(pack, cards)} if args.patch_strategy == 'shared'
                   else {name: patch_prompt(pack, {name: card}) for name, card in cards.items()})
        write(args.out, prompt_markdown(redact(patches, secrets=secrets)))
        return 0

    judge = offline_judge
    advisor = None
    if args.mode == 'api':
        require(args.judge_model, 'API 模式必须指定 --judge-model')
        client = Client.from_env()
        secrets.append(client.api_key)
        judge = api_judge(client, args.judge_model)
    if args.command == 'calibrate':
        calibration = calibrate(pack, judge, min_spread=args.min_spread, min_step=args.min_step)
        save_gate(args.out or Path('runs/calibration'), redact(calibration, secrets=secrets), redact(pack.as_dict(), secrets=secrets))
        return 0 if calibration['passed'] else 2

    models = [name.strip() for name in args.models.split(',')] if args.models else []
    require(all(models) and len(models) == len(set(models)), '模型名称必须非空且不重复')
    if args.mode == 'api':
        require(args.demo_outputs is None, 'API 模式不接受 --demo-outputs')
        candidates = load_candidates(models, args.models_config)
        secrets.extend(c.client.api_key for c in candidates)
        models, generate = api_generator(pack, candidates)
        if args.patch_model:
            advisor = api_advisor(client, args.patch_model)
    else:
        require(args.models_config is None and args.patch_model is None, '离线模式不接受 API 模型配置')
        demo_file = args.demo_outputs or args.pack.with_name('demo_outputs.json')
        models, generate = demo_generator(read_json(demo_file), models)
    out = args.out or Path('runs') / pack.pack_id
    calibration, result = run_experiment(pack, mode=args.mode, judge=judge, models=models, generate=generate,
                                         strategy=args.patch_strategy, advisor=advisor)
    save_gate(out, redact(calibration, secrets=secrets), redact(pack.as_dict(), secrets=secrets))
    if result is None:
        return 2
    data = redact(result.as_dict(), secrets=secrets)
    write(out / 'run_result.json', json_text(data))
    write(out / 'patched_prompt.md', prompt_markdown(data['patches']))
    write(out / 'report.md', markdown(data))
    write(out / 'report.html', html_report(data))
    print(f'两轮平均变化 {data["average_gain"]:+g} 分 · 最高分 {data["top_model"]}')
    for stage in data['team']:
        print(f'- {stage["stage"]} → {stage["model"]} ({stage["score"]:g}/100)')
    return 0


def main(argv=None):
    args = create_parser().parse_args(argv)
    try:
        return run_command(args)
    except (ValidationError, ApiError) as exc:
        print(f'错误：{exc}', file=sys.stderr)
        return 2
    except (OSError, UnicodeError):
        print('错误：无法读取或写入文件，请检查路径、权限和 UTF-8 编码', file=sys.stderr)
        return 2
