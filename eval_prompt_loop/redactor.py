"""Remove known credentials and common secret patterns before artifact writes."""
import re

TOKEN_PATTERNS = (
    r'\b(?:sk-[\w-]{12,}|(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[\w_]{20,}|'
    r'AKIA[A-Z0-9]{16}|xox[baprs]-[\w-]{10,}|eyJ[\w-]+\.eyJ[\w-]+\.[\w-]+)\b',
    r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----[\s\S]*?-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----',
    r'(?i)\bBearer[ \t]+[\w./+=-]{8,}',
)
ASSIGNMENT = re.compile(
    r'''(?i)(\b(?:[\w.-]*(?:api[_-]?key|access[_-]?token|client[_-]?secret|password)|token|secret)["']?\s*[:=])\s*'''
    r'''(?:"[^"\r\n]*"|'[^'\r\n]*'|(?!\$\{|\[REDACTED(?:_IP)?\])[^\s,)}\]";']+)'''
)
IP = re.compile(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])')


def redact(value, *, secrets=()):
    if isinstance(value, str):
        for secret in sorted({item for item in secrets if item}, key=len, reverse=True):
            value = value.replace(secret, '[REDACTED]')
        for pattern in TOKEN_PATTERNS:
            value = re.sub(pattern, '[REDACTED]', value)
        value = ASSIGNMENT.sub(lambda m: m[1] + '[REDACTED]', value)
        return IP.sub(lambda m: '[REDACTED_IP]' if all(int(p) <= 255 for p in m[0].split('.')) else m[0], value)
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            clean_key = redact(key, secrets=secrets)
            if clean_key in result:
                from .schema import ValidationError
                raise ValidationError('脱敏后字段名冲突，请使用不含凭证或 IP 的模型别名')
            result[clean_key] = redact(item, secrets=secrets)
        return result
    if isinstance(value, (list, tuple)):
        return [redact(item, secrets=secrets) for item in value]
    return value
