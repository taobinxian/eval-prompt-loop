"""Three-tier gate. A failed gate prevents candidate spending and ranking."""
from .schema import Judgment, TIERS, ValidationError, number, object_value, require


def gate(pack, cards, *, min_spread=30.0, min_step=10.0):
    number(min_spread, 'min_spread', 0, 100)
    number(min_step, 'min_step', 0, 100)
    require(set(cards) == set(TIERS), '校准必须有三档评审卡')
    poor, medium, good = (cards[tier].total for tier in TIERS)
    spread = round(good - poor, 2)
    lower, upper = round(medium - poor, 2), round(good - medium, 2)
    checks = {
        'strict_order': poor < medium < good,
        'min_spread': spread >= min_spread,
        'poor_to_medium': lower >= min_step,
        'medium_to_good': upper >= min_step,
    }
    failed = [name for name, ok in checks.items() if not ok]
    flat = [dim.id for dim in pack.dimensions
            if cards['good'].dimensions[dim.id].score - cards['poor'].dimensions[dim.id].score < 1]
    advice = []
    if failed:
        advice = [
            f'{dim.name}：将 1 分与 5 分改写为相反的可观察行为，补一个只有 3 分条件成立的中档样本。'
            for dim in pack.dimensions if dim.id in flat
        ] or ['核对相邻样本在高权重维度的差异，让每档多出可以直接指出的交付证据。']
    return {
        'passed': not failed, 'scores': dict(zip(TIERS, (poor, medium, good))), 'spread': spread,
        'steps': {'poor_to_medium': lower, 'medium_to_good': upper},
        'min_spread': min_spread, 'min_step': min_step, 'failed_checks': failed, 'flat_dimensions': flat,
        'advice': advice, 'judgments': {tier: cards[tier].as_dict() for tier in TIERS},
    }


def calibrate(pack, judge, **thresholds):
    cards, failed = {}, []
    for tier in TIERS:
        try:
            cards[tier] = judge(pack, pack.calibration_samples[tier].content)
        except ValidationError as exc:
            failed.append((tier, str(exc)))
    if failed:
        return {
            'passed': False, 'scores': {tier: cards[tier].total if tier in cards else None for tier in TIERS},
            'spread': None, 'steps': {}, 'failed_checks': [f'invalid_judgment:{tier}' for tier, _ in failed],
            'flat_dimensions': [], 'advice': [f'{tier}：{error}，修正评审卡后重新校准。' for tier, error in failed],
            'judgments': {tier: card.as_dict() for tier, card in cards.items()},
            'min_spread': thresholds.get('min_spread', 30), 'min_step': thresholds.get('min_step', 10),
        }
    return gate(pack, cards, **thresholds)


def import_gate(pack, raw):
    raw = object_value(raw, 'calibration')
    cards = object_value(raw.get('judgments'), '校准评审卡')
    return gate(pack, {tier: Judgment.parse(pack, card) for tier, card in cards.items()},
                min_spread=raw.get('min_spread', 30), min_step=raw.get('min_step', 10))
