#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contract_utils.py —— G04「图中文字修正·双语」Skill 的契约工具层。

职责：
1. load_case()     读 /input/case.json，返回 (case_id, output_contract 顶层字段列表, 整个 case dict)。
2. ensure_fields() 把 output_contract 全部字段补全到 result dict（setdefault 占位），保证一个字段都不漏。
3. missing_fields() 返回契约里缺失或为空的字段（供 verify 判 FAIL）。
4. write_result() / finalize() 写 /app/output/result.json（UTF-8、键稳定排序、不转义中文）。
5. normalize_target_languages() 把 case 里各种 target_language 写法归一为 (语言码列表, 是否双语)。

零外部依赖，只用标准库；可在缺 PIL/matplotlib 的环境独立运行。
"""
import json
import os
import sys

PLACEHOLDER = "未报告"

# 目标语言的候选键名（按优先级，只从 case 读取，绝不擅自决定翻译方向）
_TARGET_KEYS = ("target_language", "target_languages", "language", "lang", "locale")


def load_case(case_path):
    """读 case.json。返回 (case_id, contract_fields, case)。

    output_contract 可能是 list[str]（字段名），也可能是 dict（字段名 → 说明/类型）。
    """
    with open(case_path, "r", encoding="utf-8") as f:
        case = json.load(f)
    case_id = case.get("case_id") or case.get("id") or case.get("challenge_id") or ""
    oc = case.get("output_contract") or case.get("output_contract_fields") or case.get("outputs") or []
    if isinstance(oc, dict):
        fields = sorted(k for k in oc.keys())
    elif isinstance(oc, list):
        fields = [x for x in oc if isinstance(x, str)]
    else:
        fields = []
    return (str(case_id), fields, case)


def ensure_fields(result, fields, placeholder=PLACEHOLDER):
    """把契约字段补全到 result dict（原地修改并返回）。缺失或空值用占位。"""
    result = dict(result) if result is not None else {}
    for k in fields:
        v = result.get(k)
        if v is None or v == "" or v == [] or v == {}:
            result[k] = placeholder
    return result


def missing_fields(result, fields):
    """返回契约里缺失（或为空）的字段列表。空列表 = 通过。"""
    result = result or {}
    return [k for k in fields if (k not in result) or result.get(k) in (None, "", [], {})]


def write_result(result, output_dir, indent=2, case_id=None):
    """写 result.json 到 output_dir，返回写入路径。result 缺 case_id 时用参数补。"""
    os.makedirs(output_dir, exist_ok=True)
    path = os.path.join(output_dir, "result.json")
    if case_id and not result.get("case_id"):
        result["case_id"] = case_id
    payload = {
        "case_id": result.get("case_id", ""),
        "status": result.get("status", "partial"),
        "sources": result.get("sources", []),
        "uncertainty": result.get("uncertainty", []),
    }
    # 契约字段在前，附加信息在后；键稳定排序，避免覆盖基础字段
    for k in sorted(result.keys()):
        payload.setdefault(k, result[k])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=indent, sort_keys=True)
    return path


def finalize(result, case, output_dir, indent=2):
    """export 一步到位：按 case 的 output_contract 补全字段 + 填 case_id + 写 result.json。

    case 可以是 dict（load_case 返回的第三个值）或 (case_id, fields) 元组。返回写入路径。
    """
    if isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id") or ""
        oc = case.get("output_contract") or case.get("output_contract_fields") or case.get("outputs") or []
        if isinstance(oc, dict):
            fields = sorted(oc.keys())
        else:
            fields = [x for x in oc if isinstance(x, str)]
    else:
        case_id, fields = case
    result = ensure_fields(result, fields)
    if not result.get("case_id"):
        result["case_id"] = str(case_id)
    if not result.get("status"):
        result["status"] = "partial"
    return write_result(result, output_dir, indent=indent, case_id=str(case_id))


def okay(result):
    """标 status=ok 并返回。"""
    result["status"] = "ok"
    return result


def partial(result, note):
    """标 status=partial 并记一条 uncertainty/说明。"""
    result["status"] = "partial"
    unc = result.setdefault("uncertainty", [])
    if isinstance(unc, list) and note not in unc:
        unc.append(note)
    return result


def _flatten_string_list(value):
    """把 case 里的 target 值拍平为字符串列表：支持 'zh' / ['en','zh'] / 'en,zh' / 'en zh'。"""
    if value is None:
        return []
    if isinstance(value, str):
        # 逗号/空格/斜杠分隔
        parts = [p for p in value.replace("/", ",").replace("，", ",").replace("、", ",").split(",")]
        out = []
        for p in parts:
            p = p.strip().lower()
            if p:
                out.append(p)
        return out
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            out.extend(_flatten_string_list(item))
        return out
    return [str(value).lower()]


def normalize_target_languages(case):
    """从 case 抽取目标语言，归一为 (language_codes, bilingual)。

    - 单一语言 'zh' / 'en' / ['zh'] / ['en'] → (['zh'], False) / (['en'], False)
    - 显式双语 'bilingual' / 'both' / 'zh-en' / 'en-zh' / 'zh+en' → (['zh','en'], True)
    - 列表 ['en','zh'] → (['en','zh'], False)（两个独立语言版本，不合并）
    """
    raw = None
    src = case.get("input") if isinstance(case.get("input"), dict) else {}
    for k in _TARGET_KEYS:
        if src.get(k):
            raw = src[k]
            break
    if raw is None:
        for k in _TARGET_KEYS:
            if case.get(k):
                raw = case[k]
                break
    if raw is None and isinstance(case.get("task"), dict):
        for k in _TARGET_KEYS:
            if case["task"].get(k):
                raw = case["task"][k]
                break

    parts = _flatten_string_list(raw)
    bilingual_markers = {"bilingual", "both", "zh-en", "en-zh", "zh+en", "en+zh", "中英", "双语", "zh_en", "en_zh"}
    langs = []
    bilingual = False
    for p in parts:
        if p in bilingual_markers:
            bilingual = True
            continue
        if p in ("zh", "cn", "chinese", "中文", "ch", "zho", "chi"):
            langs.append("zh")
        elif p in ("en", "english", "英文", "eng"):
            langs.append("en")
        else:
            langs.append(p)  # 保留未知码，交给上层判断
    # 去重保序
    seen = set()
    langs = [x for x in langs if not (x in seen or seen.add(x))]
    # 若显式双语但没有语言码，补默认中英
    if bilingual and not langs:
        langs = ["zh", "en"]
    return langs, bilingual


def main(argv):
    """selftest 用：python3 contract_utils.py --case X --check 打印契约与缺失。"""
    if "--case" in argv and "--check" in argv:
        case_path = argv[argv.index("--case") + 1]
        case_id, fields, _ = load_case(case_path)
        print("case_id:", case_id)
        print("contract_fields(%d):" % len(fields), fields)
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
