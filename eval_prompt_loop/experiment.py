"""Two rounds using fixed input and rubric, followed by stage-level routing."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json

from .calibrator import calibrate, import_gate
from .evaluator import load_judgments
from .llm_client import Client
from .prompt_patcher import patch_prompt
from .schema import Pack, RunResult, object_value, read_json, require, string


@dataclass(frozen=True)
class Candidate:
    name: str
    model: str
    client: Client


def load_candidates(names, config_path):
    if config_path:
        raw = object_value(read_json(config_path), 'models-config')
        specs = object_value(raw.get('models'), 'models')
    else:
        specs = {name: {} for name in names}
    selected = names or list(specs)
    require(bool(selected), 'API 模式需要 --models 或 --models-config')
    candidates = []
    for name in selected:
        row = object_value(specs.get(name), '模型配置')
        require(set(row) <= {'model', 'base_url_env', 'api_key_env'}, '模型配置只接受模型标识和环境变量名')
        candidates.append(Candidate(name, string(row.get('model', name), '模型标识'),
                                    Client.from_env(**{k: row[k] for k in ('base_url_env', 'api_key_env') if k in row})))
    return candidates


def demo_generator(raw, names):
    models = object_value(object_value(raw, 'demo_outputs').get('models'), 'demo_outputs.models')
    selected = names or list(models)
    require(bool(selected), '离线输出至少需要一个模型')
    for name in selected:
        item = object_value(models.get(name), '模型离线输出')
        for key in ('round1', 'round2'):
            string(item.get(key), key)

    def generate(name, _, round_no):
        return models[name][f'round{round_no}']
    return selected, generate


def api_generator(pack, candidates):
    by_name = {candidate.name: candidate for candidate in candidates}
    sample = pack.sample_input if isinstance(pack.sample_input, str) else json.dumps(pack.sample_input, ensure_ascii=False)

    def generate(name, prompt, _):
        candidate = by_name[name]
        return candidate.client.complete(candidate.model, [
            {'role': 'system', 'content': prompt},
            {'role': 'user', 'content': sample},
        ])
    return list(by_name), generate


def assemble(pack, *, mode, calibration, round1, round2, patches):
    first = load_judgments(pack, round1['judgments'])
    second = load_judgments(pack, round2['judgments'])
    require(set(first) == set(second), '两轮必须使用相同模型')
    stage_team = []
    for step in pack.workflow_steps:
        dims = [dim for dim in pack.dimensions if dim.workflow_stage == step.step_id]
        points = {
            model: sum(card.dimensions[d.id].score / d.max_score * d.weight for d in dims)
                   / sum(d.weight for d in dims) * 100
            for model, card in second.items()
        }
        winner = max(points, key=lambda model: (points[model], second[model].total, model))
        detail = '；'.join(f'{d.name} {second[winner].dimensions[d.id].score:g}/5：'
                         + second[winner].dimensions[d.id].strengths[0] for d in dims)
        stage_team.append({'step_id': step.step_id, 'stage': step.name, 'model': winner,
                           'score': round(points[winner], 2), 'rationale': detail})
    top = max(second, key=lambda name: (second[name].total, name))
    gain = sum(second[m].total - first[m].total for m in first) / len(first)
    return RunResult(pack, mode, calibration,
                     {**round1, 'judgments': {m: card.as_dict() for m, card in first.items()}},
                     patches, {**round2, 'judgments': {m: card.as_dict() for m, card in second.items()}},
                     stage_team, top, round(gain, 2))


def run_experiment(pack, *, mode, judge, models, generate, strategy='shared', advisor=None):
    calibration = calibrate(pack, judge)
    if not calibration['passed']:
        return calibration, None
    with ThreadPoolExecutor(max_workers=min(4, len(models))) as pool:
        def run_round(prompts, number):
            outputs = dict(zip(models, pool.map(lambda name: generate(name, prompts[name], number), models)))
            cards = dict(zip(models, pool.map(lambda name: judge(pack, outputs[name]), models)))
            return {'outputs': outputs, 'judgments': {m: card.as_dict() for m, card in cards.items()}}, cards

        first, cards = run_round(dict.fromkeys(models, pack.baseline_prompt), 1)
        if strategy == 'shared':
            patches = {'shared': patch_prompt(pack, cards, advisor=advisor)}
            prompts = dict.fromkeys(models, patches['shared']['prompt'])
        else:
            patches = {name: patch_prompt(pack, {name: card}, advisor=advisor) for name, card in cards.items()}
            prompts = {name: item['prompt'] for name, item in patches.items()}
        second, _ = run_round(prompts, 2)
    result = assemble(pack, mode=mode, calibration=calibration, round1=first, round2=second, patches=patches)
    return calibration, result


def import_result(data):
    data = object_value(data, 'run-data')
    require(data.get('version', 1) == 1, 'run-data 版本不受支持')
    pack = Pack.parse(data.get('pack'))
    calibration = import_gate(pack, data.get('calibration'))
    require(calibration['passed'], '校准未通过，无法生成模型排名报告')
    mode = data.get('mode', 'manual')
    require(mode in ('manual', 'offline', 'api'), 'run-data mode 无效')
    first, second = (object_value(data.get(stage), stage) for stage in ('round1', 'round2'))
    cards = load_judgments(pack, first.get('judgments'))
    patches = object_value(data.get('patches', {}), 'patches')
    if not patches:
        patches = {'shared': patch_prompt(pack, cards)}
    require(set(patches) in ({'shared'}, set(cards)), '补齐提示词必须是 shared 或完整的逐模型集合')
    clean = {}
    for model, raw in patches.items():
        patch = object_value(raw, 'patch')
        prompt = string(patch.get('prompt'), '补齐提示词')
        group = cards if set(patches) == {'shared'} else {model: cards[model]}
        # Deficits are reconstructed from scorecards, including when imported JSON disagrees.
        evidence = patch_prompt(pack, group)
        clean[model] = {**evidence, 'prompt': prompt, 'diff': string(patch.get('diff', evidence['diff']), '提示词差异')}
    return assemble(pack, mode=mode, calibration=calibration, round1=first, round2=second, patches=clean)
