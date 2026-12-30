import importlib.util, json, os, sys, tempfile, time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
MOD_PATH = str(ROOT / 'plugin' / 'main_session_router.py')
# 先建测试配置（写临时目录，不碰生产）
TMPD = tempfile.mkdtemp(prefix='qr-main-router-test-')
CFG_P = os.path.join(TMPD, 'test_main_router_cfg.json')
cfg = {
    "enabled": True,
    "decision_log_path": os.path.join(TMPD, 'test_router_audit.jsonl'),
    "matrix_json_path": str(ROOT / 'capability' / 'matrix_public.json'),
    "state_db_path": "/nonexistent-state.db",
    "blacklist": ["qwen3.8-flash"],
    "need_pro_threshold": 0.8,
}
open(CFG_P, 'w').write(json.dumps(cfg))
os.environ['QUOTA_ROUTER_MAIN_ROUTER_CONFIG'] = CFG_P

spec = importlib.util.spec_from_file_location('msr', MOD_PATH)
msr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(msr)

results = []
def check(name, cond, extra=''):
    results.append((name, bool(cond)))
    print(f"{'PASS' if cond else 'FAIL'} {name} {extra if not cond else ''}")

# 1. 新式 SDK 声明严格校验能否通过（hermes_sdk 由 Hermes 宿主提供，独立环境跳过）
try:
    from hermes_sdk import Plugin
except Exception as exc:  # noqa: BLE001
    print(f'SKIP SDK declarations check ({type(exc).__name__}: {exc})')
else:
    p = Plugin()
    try:
        msr.register_on(p)
        dec = p.declarations()
        check('SDK declarations pass strict validation', True, str(dec)[:120])
    except Exception as e:
        check('SDK declarations pass strict validation', False, f'{type(e).__name__}: {e}')

# 2. filter_supply: 黑名单 qwen3.8-flash 不进候选
cands = msr.filter_supply(msr.load_config(), {})
check('blacklist qwen3.8-flash excluded', all(c['model'] != 'qwen3.8-flash' for c in cands))
check('plan_first excludes deepseek payg', all(c['group'] == 'plan' for c in cands))

# 3. plan_first=False 时 deepseek 按量进入候选
cfg2 = dict(msr.load_config(), plan_first=False)
check('plan_first=False includes deepseek payg', any(c['provider'] == 'deepseek' for c in msr.filter_supply(cfg2, {})))

# 4. 硬供给：plan 厂商额度耗尽后 plan_first 自动放开按量 deepseek
fake_quota = {"providers": {
    "kimi-coding": {"exhausted": True},
    "minimax-cn": {"week": {"remaining_pct": 0}},
    "alibaba-token-plan-cn": {"month": {"used_pct": 100}},
}}
supply = msr.filter_supply(msr.load_config(), fake_quota)
check('all plans exhausted -> payg supply opened', any(c['provider'] == 'deepseek' for c in supply))

# 5. 概率护栏：choice 选 flash 但 need_pro=0.99 -> 强制改为菜单首个 pro
orig_call = msr.call_decision_model
msr.call_decision_model = lambda payload, cfg: {
    "ok": True, "choice": "kimi-coding/k3.2-flash", "confidence": 0.9, "top_prob": 0.8, "margin": 0.5,
    "difficulty": 4.1, "need_pro": 0.99, "latency_ms": 300, "input_tokens": 100
}
out = msr.decide_for_turn('s_guard', '证明这个定理的复杂度下界', 'first_turn', msr.load_config())
check('high need_pro guardrail overrides flash to pro', out and out['tier'] == 'pro' and out['model'] == 'k3.1-pro', str(out))

# 6. 同 provider llm_request 当轮替换模型
msr._SESSIONS.clear()
msr._SESSIONS['s_same'] = {'pending': {'provider': 'kimi-coding', 'model': 'k3.1-pro', 'ts': time.time(), 'applied': False, 'reason': 'test', 'need_pro': 0.99}}
ev = SimpleNamespace(session_id='s_same', model='k3.2-flash', provider='kimi-coding', request={'model': 'k3.2-flash', 'messages': [{'role': 'user', 'content': 'hi'}]})
rep = msr._mw_llm_request(None, ev)
check('same provider -> ReplaceRequest with target model', rep is not None and rep.request['model'] == 'k3.1-pro', str(rep))
# 重复消费不重复改
check('pending applied once only', msr._mw_llm_request(None, ev) is None)

# 7. 跨 provider 且 override 成功 -> 保持本轮原请求不改（失败时的同厂兜底见 #17）
called = []
msr._write_cross_provider_override = lambda sid, prov, model: (called.append((sid, prov, model)) or (True, 'ok'))
msr._SESSIONS['s_cross'] = {'pending': {'provider': 'minimax-cn', 'model': 'MiniMax-M4', 'ts': time.time(), 'applied': False, 'reason': 'test'}}
ev2 = SimpleNamespace(session_id='s_cross', model='k3.2-flash', provider='kimi-coding', request={'model': 'k3.2-flash'})
rep2 = msr._mw_llm_request(None, ev2)
check('cross provider override ok -> keep current request & call override writer', rep2 is None and called == [('s_cross', 'minimax-cn', 'MiniMax-M4')], f'{rep2} {called}')

# 8. decision model 超时/异常 -> 不改状态、记 error 审计、不抛异常
def boom(payload, cfg):
    raise TimeoutError('timed out')
msr.call_decision_model = boom
out_to = msr.decide_for_turn('s_timeout', '困难任务', 'first_turn', msr.load_config())
check('timeout -> None and no pending target', out_to is None and 's_timeout' not in msr._SESSIONS or not msr._SESSIONS.get('s_timeout', {}).get('pending'))

# 9. 首轮 hook 触发 → _SESSIONS 写入 pending；随后同厂 llm_request 替换成功
msr._SESSIONS.clear()
msr.call_decision_model = lambda payload, cfg: {
    "ok": True, "choice": "alibaba-token-plan-cn/qwen4-max", "confidence": 0.99, "top_prob": 0.99, "margin": 0.95,
    "difficulty": 3.8, "need_pro": 0.995, "latency_ms": 320, "input_tokens": 900
}
msr._on_turn_before_start(None, SimpleNamespace(session_id='s_hook1', is_first_turn=True, platform='tui', user_message='帮我重构整个鉴权子系统并验证兼容性'))
check('hook first turn sets pending', msr._SESSIONS.get('s_hook1', {}).get('pending', {}).get('model') == 'qwen4-max')
ev3 = SimpleNamespace(session_id='s_hook1', model='qwen4-35b-a3b', provider='alibaba-token-plan-cn', request={'model': 'qwen4-35b-a3b'})
rep3 = msr._mw_llm_request(None, ev3)
check('hook first turn same provider in-turn switch works', rep3 is not None and rep3.request['model'] == 'qwen4-max')

# 10. post_compaction 事件设置标记 → 下轮 before_start 以 post_compaction 触发评估
msr._SESSIONS.clear()
msr._on_session_compacted(None, SimpleNamespace(session_id='s_comp'))
msr._on_turn_before_start(None, SimpleNamespace(session_id='s_comp', is_first_turn=False, platform='tui', user_message='继续推进'))
check('compaction triggers next-turn re-evaluation', msr._SESSIONS['s_comp'].get('eval_count') == 1 and msr._SESSIONS['s_comp']['pending']['reason'] == 'post_compaction')

# 11. 关闭开关时完全 no-op
msr._CFG_CACHE['data']['enabled'] = False
msr._SESSIONS.clear()
msr._on_turn_before_start(None, SimpleNamespace(session_id='s_off', is_first_turn=True, platform='tui', user_message='hello'))
check('enabled=False is complete no-op', len(msr._SESSIONS) == 0)
msr._CFG_CACHE['data']['enabled'] = True

# 12. 真实 System One 调用（端到端真接口，测一次简单 + 一次困难）
msr.call_decision_model = orig_call
real_c = msr.load_config()
if not msr._api_key(real_c):
    print('SKIP live decision-model checks (#12-#14): api_key_env not set')
else:
    r_easy = msr.decide_for_turn('s_real_easy', '把「今天天气很好，适合出门散步」翻译成英文', 'first_turn', real_c)
    r_hard = msr.decide_for_turn('s_real_hard', '设计一个支持 100 万 QPS 的分布式时钟同步与因果一致性方案，分析拜占庭容错下的下界并给出形式化证明思路', 'first_turn', real_c)
    print('REAL easy ->', r_easy)
    print('REAL hard ->', r_hard)
    check('real System One call returns valid decisions', r_easy and r_hard and r_easy.get('model') != r_hard.get('model'))


    # 13. prefer_current_provider：当前在 kimi-coding 时只在 kimi 菜单内选
    out_kimi = msr.decide_for_turn('s_kimi_only', '设计复杂分布式协议并给出证明', 'first_turn', real_c, current_provider='kimi-coding')
    check('prefer_current_provider keeps target in kimi-coding', out_kimi and out_kimi['provider'] == 'kimi-coding', str(out_kimi))

    # 14. prefer_current_provider：当前在百炼时只在百炼菜单内选（困难题 -> qwen4-max）
    out_bl = msr.decide_for_turn('s_bl_only', '证明黎曼猜想的某引理并分析计算复杂度下界', 'first_turn', real_c, current_provider='alibaba-token-plan-cn')
    check('prefer_current_provider keeps target in alibaba-token-plan-cn', out_bl and out_bl['provider'] == 'alibaba-token-plan-cn', str(out_bl))

# 15. current_hint_from_db 从 temp state.db 读出 gateway_runtime.provider/model（不依赖 prompt_cache_clock）
import sqlite3, tempfile
tmp_db = tempfile.mktemp(suffix='.db')
con = sqlite3.connect(tmp_db)
con.execute('create table sessions (id text primary key, model text, model_config text, prompt_cache_clock text)')
con.execute('insert into sessions values (?,?,?,?)', ('s_bot', 'qwen3.8-flash',
    json.dumps({'_context_route': {'provider': 'alibaba-token-plan-cn', 'model': 'qwen3.8-flash'},
                'gateway_runtime': {'provider': 'alibaba-token-plan-cn', 'model': 'qwen3.8-flash'}}),
    json.dumps({'route': ['alibaba-token-plan-cn', 'https://x', 'qwen3.8-flash']})))
con.commit(); con.close()
hint = msr.current_hint_from_db({'state_db_path': tmp_db}, 's_bot')
check('current_hint_from_db reads gateway_runtime', hint['provider'] == 'alibaba-token-plan-cn' and hint['model'] == 'qwen3.8-flash', str(hint))
hint2 = msr.current_hint_from_db({'state_db_path': tmp_db}, 'does_not_exist')
check('current_hint_from_db missing session -> None no raise', hint2['provider'] is None and hint2['error'] is None, str(hint2))

# 16. decide_for_turn 用 DB hint 缩同厂菜单（不再跨厂选出 minimax；黑名单 qwen3.8-flash 不在同厂菜单）
cfg_hint = dict(real_c, state_db_path=tmp_db)
captured_menu = {}
def fake_call(payload, cfg):
    criteria = payload['questions']['route_choice']['criteria']
    keys = list(criteria.keys())
    captured_menu['keys'] = keys
    choice = 'minimax-cn/MiniMax-M3.1-Flash' if 'minimax-cn/MiniMax-M3.1-Flash' in keys else keys[0]
    return {'ok': True, 'choice': choice, 'need_pro': 0.1, 'difficulty': 0.3, 'confidence': 0.5, 'top_prob': 0.5, 'margin': 0.1, 'latency_ms': 1}
msr.call_decision_model = fake_call
out_bot = msr.decide_for_turn('s_bot', '帮我看下这段日志什么意思', 'cache_cold', cfg_hint)
msr.call_decision_model = orig_call
check('decide_for_turn with DB hint restricts menu to current provider',
      bool(captured_menu.get('keys')) and all(k.startswith('alibaba-token-plan-cn/') for k in captured_menu['keys'])
      and out_bot and out_bot['provider'] == 'alibaba-token-plan-cn',
      f"menu={captured_menu.get('keys')} out={out_bot}")
check('same-provider menu excludes blacklisted qwen3.8-flash',
      'alibaba-token-plan-cn/qwen3.8-flash' not in captured_menu.get('keys', []))

# 17. 跨厂失败 -> 当轮同厂兜底 ReplaceRequest（Bot Chat / detached 会话场景）
msr._SESSIONS.setdefault('s_bot2', {})['pending'] = {'provider': 'minimax-cn', 'model': 'MiniMax-M3.1-Flash', 'tier': 'flash', 'ts': time.time(), 'applied': False, 'reason': 'cache_cold', 'need_pro': 0.1, 'difficulty': 0.3}
orig_wr = msr._write_cross_provider_override
msr._write_cross_provider_override = lambda sid, p, m: (False, 'session not found')
ev2 = SimpleNamespace(session_id='s_bot2', model='qwen3.8-flash', provider='alibaba-token-plan-cn', request={'model': 'qwen3.8-flash', 'messages': []})
rep = msr._mw_llm_request(None, ev2)
msr._write_cross_provider_override = orig_wr
check('cross-provider fail -> same-provider in-turn fallback ReplaceRequest',
      rep is not None and getattr(rep, 'request', {}).get('model') == 'qwen4-35b-a3b',
      str(getattr(rep, 'request', None)))

# 18. 黑名单常驻兜底（Bot Chat 每轮回退也不怕）
msr._SESSIONS.pop('s_bl_loop', None)
ev3 = SimpleNamespace(session_id='s_bl_loop', model='qwen3.8-flash', provider='alibaba-token-plan-cn', request={'model': 'qwen3.8-flash', 'messages': []})
rep3 = msr._mw_llm_request(None, ev3)
check('blacklisted req_model -> forced same-provider replace without pending',
      rep3 is not None and rep3.request.get('model') == 'qwen4-35b-a3b', str(getattr(rep3, 'request', None)))
rep3b = msr._mw_llm_request(None, SimpleNamespace(session_id='s_bl_loop', model='qwen3.8-flash', provider='alibaba-token-plan-cn', request={'model': 'qwen3.8-flash', 'messages': []}))
check('blacklist fallback persists across turns', rep3b is not None and rep3b.request.get('model') == 'qwen4-35b-a3b')
rep3c = msr._mw_llm_request(None, SimpleNamespace(session_id='s_bl_loop', model='qwen4-35b-a3b', provider='alibaba-token-plan-cn', request={'model': 'qwen4-35b-a3b', 'messages': []}))
check('non-blacklisted model untouched by fallback', rep3c is None)
msr._SESSIONS['s_bl_tgt'] = {'target': {'provider': 'alibaba-token-plan-cn', 'model': 'qwen4-max', 'tier': 'pro', 'ts': time.time()}}
rep4 = msr._mw_llm_request(None, SimpleNamespace(session_id='s_bl_tgt', model='qwen3.8-flash', provider='alibaba-token-plan-cn', request={'model': 'qwen3.8-flash', 'messages': []}))
check('blacklist fallback prefers last target model', rep4 is not None and rep4.request.get('model') == 'qwen4-max', str(getattr(rep4, 'request', None)))

passed = sum(1 for _, ok in results if ok)
print(f'\nTOTAL {passed}/{len(results)} passed')
if passed != len(results):
    sys.exit(1)
