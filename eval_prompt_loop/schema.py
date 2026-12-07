"""Pack and scorecard contracts shared by all execution modes."""
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re

TIERS = ('poor', 'medium', 'good')
FEEDBACK = ('strengths', 'weaknesses', 'fix_suggestions')


class ValidationError(ValueError):
    pass


def require(condition, label):
    if not condition:
        raise ValidationError(label)


def object_value(value, label):
    require(isinstance(value, dict), f'{label} 必须是对象')
    return value


def string(value, label):
    require(isinstance(value, str) and bool(value.strip()), f'{label} 必须是非空字符串')
    return value


def strings(value, label, *, nonempty=False):
    require(isinstance(value, list) and (not nonempty or bool(value)), f'{label} 必须是字符串列表')
    return tuple(string(item, label) for item in value)


def slug(value, label):
    require(isinstance(value, str) and bool(re.fullmatch(r'[a-z0-9]+(?:[-_][a-z0-9]+)*', value)),
            f'{label} 必须是小写标识符')
    return value


def number(value, label, minimum, maximum):
    require(type(value) in (int, float) and minimum <= value <= maximum and math.isfinite(value),
            f'{label} 必须介于 {minimum} 和 {maximum}')
    return value


def parse_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'JSON 不允许重复字段')
            result[key] = value
        return result

    def invalid_constant(_):
        raise ValidationError('JSON 不允许 NaN 或 Infinity')

    try:
        return json.loads(text, object_pairs_hook=unique, parse_constant=invalid_constant)
    except json.JSONDecodeError as exc:
        raise ValidationError(f'JSON 格式错误（第 {exc.lineno} 行，第 {exc.colno} 列）') from None


def read_json(path):
    return parse_json(Path(path).read_text(encoding='utf-8'))


@dataclass(frozen=True)
class Step:
    step_id: str
    order: int
    name: str
    description: str
    must_precede: tuple[str, ...]


@dataclass(frozen=True)
class Signals:
    required_keywords: tuple[str, ...] = ()
    forbidden_patterns: tuple[str, ...] = ()
    min_length: int = 0
    order_pairs: tuple[tuple[str, str], ...] = ()

    @classmethod
    def parse(cls, value):
        data = object_value(value, 'signals')
        keywords = strings(data.get('required_keywords', []), 'required_keywords')
        require(len({word.casefold() for word in keywords}) == len(keywords), 'required_keywords 不允许重复')
        patterns = strings(data.get('forbidden_patterns', []), 'forbidden_patterns')
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error:
                raise ValidationError('forbidden_patterns 含无效正则') from None
        length = data.get('min_length', 0)
        require(type(length) is int and length >= 0, 'min_length 必须是非负整数')
        pairs = data.get('order_pairs', [])
        require(isinstance(pairs, list), 'order_pairs 必须是列表')
        checked = []
        for pair in pairs:
            parts = strings(pair, 'order_pairs')
            require(len(parts) == 2 and parts[0].casefold() != parts[1].casefold(),
                    '每个 order_pairs 元素必须包含两个不同的关键词')
            checked.append(parts)
        return cls(keywords, patterns, length, tuple(checked))


@dataclass(frozen=True)
class Dimension:
    id: str
    name: str
    weight: int
    workflow_stage: str
    max_score: int
    anchors: dict
    signals: Signals


@dataclass(frozen=True)
class Sample:
    label: str
    content: str
    expected_weak_dims: tuple[str, ...]


@dataclass(frozen=True)
class Pack:
    pack_id: str
    title: str
    description: str
    baseline_prompt: str
    sample_input: str | dict | list
    workflow_steps: tuple[Step, ...]
    hard_constraints: tuple[str, ...]
    dimensions: tuple[Dimension, ...]
    calibration_samples: dict[str, Sample]

    @classmethod
    def load(cls, path):
        return cls.parse(read_json(path))

    @classmethod
    def parse(cls, value):
        data = object_value(value, 'pack')
        raw_steps = data.get('workflow_steps')
        require(isinstance(raw_steps, list) and raw_steps, 'workflow_steps 至少包含一步')
        steps = []
        for index, row in enumerate(raw_steps, 1):
            row = object_value(row, 'workflow_steps 项')
            require(type(row.get('order')) is int and row['order'] == index, '工作流 order 必须从 1 连续递增')
            edges = strings(row.get('must_precede', []), 'must_precede')
            require(len(set(edges)) == len(edges), 'must_precede 不允许重复')
            steps.append(Step(slug(row.get('step_id'), 'step_id'), index, string(row.get('name'), '步骤名'),
                              string(row.get('description'), '步骤说明'), edges))
        order = {step.step_id: step.order for step in steps}
        require(len(order) == len(steps), 'step_id 不允许重复')
        require(len({s.name.casefold() for s in steps}) == len(steps), '步骤名不允许重复')
        for step in steps:
            require(all(order.get(edge, 0) > step.order for edge in step.must_precede),
                    'must_precede 只能指向已定义且排在后面的步骤')
        raw_dims = data.get('dimensions')
        require(isinstance(raw_dims, list) and 3 <= len(raw_dims) <= 6, 'dimensions 必须包含 3–6 项')
        dimensions = []
        for row in raw_dims:
            row = object_value(row, 'dimensions 项')
            anchors = object_value(row.get('anchors'), 'anchors')
            require(set(anchors) == {'1', '3', '5'}, 'anchors 必须恰好包含 1、3、5')
            checked_anchors = {key: string(anchors[key], f'anchor {key}') for key in ('1', '3', '5')}
            weight = row.get('weight')
            require(type(weight) is int and weight > 0, 'weight 必须是正整数')
            maximum = row.get('max_score', 5)
            require(type(maximum) is int and maximum == 5, 'max_score 必须与 1/3/5 锚点一致')
            stage = slug(row.get('workflow_stage'), 'workflow_stage')
            require(stage in order, 'workflow_stage 引用了未知步骤')
            dimensions.append(Dimension(slug(row.get('id'), '维度 id'), string(row.get('name'), '维度名'),
                                        weight, stage, maximum, checked_anchors, Signals.parse(row.get('signals', {}))))
        require(sum(d.weight for d in dimensions) == 100, '维度权重合计必须为 100')
        ids = {d.id for d in dimensions}
        require(len(ids) == len(dimensions), '维度 id 不允许重复')
        require({d.workflow_stage for d in dimensions} == set(order), '每个工作流步骤至少需要一个评测维度')
        raw_samples = object_value(data.get('calibration_samples'), 'calibration_samples')
        require(set(raw_samples) == set(TIERS), '校准样本必须恰好包含 poor、medium、good')
        samples = {}
        for tier in TIERS:
            row = object_value(raw_samples[tier], f'{tier} 样本')
            weak = strings(row.get('expected_weak_dims', []), 'expected_weak_dims')
            require(set(weak) <= ids, 'expected_weak_dims 引用了未知维度')
            samples[tier] = Sample(string(row.get('label'), '样本标签'), string(row.get('content'), '样本内容'), weak)
        sample_input = data.get('sample_input')
        require((isinstance(sample_input, str) and bool(sample_input.strip()))
                or (isinstance(sample_input, (dict, list)) and bool(sample_input)),
                'sample_input 必须是非空文本、对象或列表')
        return cls(slug(data.get('pack_id'), 'pack_id'), string(data.get('title'), 'title'),
                   string(data.get('description'), 'description'), string(data.get('baseline_prompt'), 'baseline_prompt'),
                   sample_input, tuple(steps), strings(data.get('hard_constraints'), 'hard_constraints'),
                   tuple(dimensions), samples)

    def as_dict(self):
        # JSON round-trip converts frozen sequences into the documented wire lists.
        return json.loads(json.dumps(asdict(self), ensure_ascii=False, allow_nan=False))


@dataclass(frozen=True)
class Assessment:
    score: float
    strengths: tuple[str, ...]
    weaknesses: tuple[str, ...]
    fix_suggestions: tuple[str, ...]


@dataclass(frozen=True)
class Judgment:
    dimensions: dict[str, Assessment]
    total: float

    @classmethod
    def parse(cls, pack, raw):
        data = object_value(object_value(raw, '评审卡').get('dimensions'), '评审卡 dimensions')
        require(set(data) == {d.id for d in pack.dimensions}, '评审卡必须覆盖同一 Rubric 的全部维度')
        assessed = {}
        total = 0.0
        for dim in pack.dimensions:
            row = object_value(data[dim.id], '维度评审')
            score = number(row.get('score'), '维度分数', 1, dim.max_score)
            assessed[dim.id] = Assessment(score, *(strings(row.get(key), key, nonempty=True) for key in FEEDBACK))
            total += score / dim.max_score * dim.weight
        return cls(assessed, round(total, 2))

    def as_dict(self):
        return json.loads(json.dumps(asdict(self), ensure_ascii=False, allow_nan=False))


@dataclass(frozen=True)
class RunResult:
    pack: Pack
    mode: str
    calibration: dict
    round1: dict
    patches: dict
    round2: dict
    team: list
    top_model: str
    average_gain: float

    def as_dict(self):
        result = asdict(self)
        result['version'] = 1
        return result
