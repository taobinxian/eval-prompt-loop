"""Minimal OpenAI-compatible client. No request or response body is logged."""
from dataclasses import dataclass, field
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .schema import ValidationError, object_value, parse_json, require, string

RETRYABLE = {408, 429, 500, 502, 503, 504}


class ApiError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def extract_json(text):
    text = string(text, '模型 JSON 输出').strip()
    fence = re.fullmatch(r'```(?:json)?\s*\n(.*?)\n```', text, re.S | re.I)
    return object_value(parse_json(fence[1] if fence else text), '模型 JSON 输出')


@dataclass(frozen=True)
class Client:
    base_url: str = field(repr=False)
    api_key: str = field(repr=False)
    timeout: float = 60
    retries: int = 2

    @classmethod
    def from_env(cls, *, base_url_env='OPENAI_BASE_URL', api_key_env='OPENAI_API_KEY'):
        for name in (base_url_env, api_key_env):
            require(isinstance(name, str) and bool(re.fullmatch(r'[A-Z_][A-Z0-9_]*', name)),
                    '模型配置中的环境变量名无效')
        key = os.environ.get(api_key_env, '').strip()
        require(bool(key), f'未设置 {api_key_env}')
        url = os.environ.get(base_url_env, 'https://api.openai.com/v1' if base_url_env == 'OPENAI_BASE_URL' else '').strip()
        try:
            parts = urlsplit(url)
            port = parts.port
            valid = (parts.scheme in ('https', 'http') and parts.hostname and not parts.username
                     and not parts.password and not parts.query and not parts.fragment
                     and not any(char.isspace() for char in url) and port != 0)
        except ValueError:
            valid = False
        require(valid, f'{base_url_env} 必须是有效的 HTTP(S) 基础地址')
        return cls(url.rstrip('/'), key)

    def complete(self, model, messages):
        body = json.dumps({'model': model, 'messages': messages}, ensure_ascii=False, allow_nan=False).encode('utf-8')
        req = Request(self.base_url + '/chat/completions', data=body,
                      headers={'Authorization': 'Bearer ' + self.api_key, 'Content-Type': 'application/json'})
        opener = build_opener(NoRedirect())
        for attempt in range(self.retries + 1):
            try:
                with opener.open(req, timeout=self.timeout) as response:
                    raw = response.read(8 * 1024 * 1024 + 1)
                if len(raw) > 8 * 1024 * 1024:
                    raise ApiError('API 响应超过 8 MiB')
                content = parse_json(raw.decode('utf-8'))['choices'][0]['message']['content']
                return string(content, 'API 响应内容')
            except HTTPError as exc:
                exc.close()
                if exc.code not in RETRYABLE or attempt == self.retries:
                    raise ApiError(f'API 请求失败（HTTP {exc.code}）') from None
            except (URLError, TimeoutError, OSError):
                if attempt == self.retries:
                    raise ApiError('API 连接失败或超时，请检查环境配置') from None
            except (ValidationError, UnicodeError, KeyError, IndexError, TypeError):
                raise ApiError('API 响应缺少有效的 choices[0].message.content') from None
            time.sleep(.25 * 2 ** attempt)
        raise AssertionError('retry loop exhausted')
