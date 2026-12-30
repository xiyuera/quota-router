import json, os, shutil, sys, tempfile, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugin'))
import oauth_login as ol

td = tempfile.mkdtemp(prefix='oauth-unit-')
cfg_dir = os.path.join(td, 'bailian')
os.makedirs(os.path.join(cfg_dir, 'oauth'), exist_ok=True)
Path(cfg_dir, 'config.json').write_text(json.dumps({
    'token-plan': {'aliyun_oauth': {'client_id': 'ci_test', 'session_ref': 'sess1'}}}), encoding='utf-8')
sess_path = Path(cfg_dir, 'oauth', 'sess1.json')
sess_path.write_text(json.dumps({
    'session': {'accessToken': 'at-old', 'refreshToken': 'rt-old', 'accessTokenExpiresAt': 9999999999999},
    'uid': os.getuid(), 'gid': os.getgid()}), encoding='utf-8')
os.chmod(str(sess_path), 0o600)
os.chmod(cfg_dir, 0o700)
pend = Path(td) / 'pending.json'

# 1. 生成授权 URL 参数与 PKCE challenge 数学正确
res = ol.start_authorization(config_dir=cfg_dir, pending_path=pend)
u = urllib.parse.urlparse(res['authorization_url'])
qs = urllib.parse.parse_qs(u.query)
assert qs['redirect_uri'] == [ol.DEFAULT_REDIRECT_URI], qs.get('redirect_uri')
assert qs['code_challenge_method'] == ['S256']
p0 = json.loads(pend.read_text())
item = p0[res['state']]
import hashlib, base64
expect_ch = base64.urlsafe_b64encode(hashlib.sha256(item['verifier'].encode()).digest()).decode().rstrip('=')
assert expect_ch == qs['code_challenge'][0]
print('PASS start_authorization URL & PKCE challenge match')

# 2. 空 refresh_token 拒绝写入且不破坏生产原 session 文件
sess_files = sorted(Path(cfg_dir, 'oauth').glob('*.json'), key=lambda p: p.stat().st_mtime, reverse=True)
sf = sess_files[0]
before_bytes = sf.read_bytes()
pend2 = pend.read_text()
try:
    ol.complete_authorization(f'http://127.0.0.1:12345/oauth/callback?code=abc&state={res["state"]}',
                              config_dir=cfg_dir, pending_path=pend,
                              token_post=lambda url, body, timeout: (200, {'access_token': 'at-new', 'expires_in': 3600}))
    raise AssertionError('should have raised on missing refresh_token')
except ol.OAuthFlowError as e:
    assert 'refresh_token' in str(e), str(e)
assert sf.read_bytes() == before_bytes, 'session file modified on missing refresh_token!'
print('PASS missing refresh_token rejected and file untouched')

# 重新 start 一次（前一个 state 已被消费）
res2 = ol.start_authorization(config_dir=cfg_dir, pending_path=pend)
# 3. 错误 state 拒绝
try:
    ol.complete_authorization('http://127.0.0.1:12345/oauth/callback?code=abc&state=WRONG_STATE',
                              config_dir=cfg_dir, pending_path=pend,
                              token_post=lambda *a: (200, {}))
    raise AssertionError('should reject wrong state')
except ol.OAuthFlowError as e:
    assert '过期或不匹配' in str(e)
print('PASS wrong state rejected')

# 4. 正常换票：原子写回非空 refreshToken、清掉旧 sts、permissions 0600 保持
orig_mode = oct(sf.stat().st_mode & 0o777)
captured_body = {}
def fake_post(url, body, timeout):
    captured_body.update(dict(urllib.parse.parse_qsl(body.decode())))
    return 200, {'access_token': 'NEW_AT_OK', 'refresh_token': 'NEW_RT_OK', 'expires_in': 3600}
# mock get_quota 自检不发真实请求
sys.path.insert(0, str(ROOT / 'scripts'))
import bailian_quota as bq
orig_get_quota = bq.get_quota
bq.get_quota = lambda **kw: {'ok': True, 'used_month_ratio': 0.25}
try:
    out = ol.complete_authorization(f'http://127.0.0.1:12345/oauth/callback?code=CODE_123&state={res2["state"]}',
                                    config_dir=cfg_dir, pending_path=pend, token_post=fake_post)
finally:
    bq.get_quota = orig_get_quota
assert captured_body['code'] == 'CODE_123' and captured_body['code_verifier']
after = json.loads(sf.read_text())
assert after['session']['accessToken'] == 'NEW_AT_OK'
assert after['session']['refreshToken'] == 'NEW_RT_OK'
assert after['session']['accessTokenExpiresAt'] > 0
assert 'sts' not in after['session'] and 'consoleTokens' not in after['session']
assert oct(sf.stat().st_mode & 0o777) == orig_mode == '0o600', oct(sf.stat().st_mode & 0o777)
assert out['ok'] and out['quota_check']['ok']
# state 一次性消费，第二次用同 state 必须失败
try:
    ol.complete_authorization(f'http://127.0.0.1:12345/oauth/callback?code=CODE_123&state={res2["state"]}',
                              config_dir=cfg_dir, pending_path=pend, token_post=fake_post)
    raise AssertionError('state replay should be rejected')
except ol.OAuthFlowError:
    pass
print('PASS token exchange atomic write + 0600 preserved + no stale STS + state one-time use')
shutil.rmtree(td, ignore_errors=True)
print('ALL 4 oauth_login offline unit tests PASSED (temp copy only)')
