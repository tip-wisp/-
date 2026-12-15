#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""text_fix.py —— G04「图中文字修正·双语」Skill 的脚本驱动层。

四个子命令（零模型，不消耗 token 预算）：
  scan     --case case.json --input <材料目录> --work <工作目录>
           → 抽取 SVG <text> 文本（含坐标/字体属性）与栅格图片清单、目标语言提示、
             字体要求提示、output_contract 字段，写 extracted.json + contract.json。
  verify   --input label_model.json --work <工作目录>
           → 校验契约覆盖 + 标签原文/译文 + 目标语言一致性 + 只改文字层红线 + 字体要求。
  export   --input label_model.json --work <工作目录> --output <输出目录>
           → SVG 只改文字层手术式替换（非文本元素字节级不变，掩码比对证明），
             或栅格图 PIL 叠加文字；写更新图 + label_check.json + result.json。
  selftest --work <临时目录>
           → 用 mock 案例跑通 scan→verify→export 全链（含双语与栅格兜底）。

红线实现（只改文字层）：
  - SVG：仅替换 <text>…</text> 内的文本，其余元素（rect/path/circle/g 等）逐字节保留；
    「掩码比对」把每个 <text> 元素整体替换为 <text/>，证明非文本字节零改动。
  - 栅格：底图不触碰，仅在原坐标叠加文字层。
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from contract_utils import (finalize, missing_fields, normalize_target_languages,
                            okay, partial, PLACEHOLDER)

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def _write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def _resolve(base, env, default):
    return base if base is not None else (os.environ.get(env) or default)


_TEXT_EXTS = {".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml"}
_IMG_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
_SVG_EXTS = {".svg", ".xml"}

# 匹配 <text ...> ... </text>（含跨行、大小写不敏感）
_SVG_TEXT_RE = re.compile(r"(<text\b[^>]*>)(.*?)(</text>)", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_ATTR_RE = re.compile(r'([:\w-]+)\s*=\s*"([^"]*)"')
_ENT_RE = re.compile(r"&(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);")


def _unescape(s):
    """把 XML 实体还原为字面字符，供文本匹配使用。"""
    return (_ENT_RE.sub(lambda m: _entity_to_char(m.group(1)), str(s)))


def _entity_to_char(name):
    table = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}
    if name in table:
        return table[name]
    if name.startswith("#x") or name.startswith("#X"):
        try:
            return chr(int(name[2:], 16))
        except ValueError:
            return "?"
    if name.startswith("#"):
        try:
            return chr(int(name[1:]))
        except ValueError:
            return "?"
    return "?"


def _svg_text_blocks(path):
    """抽取 SVG 里所有 <text> 元素：返回 [{attrs, x, y, text, full}]。text 为还原实体后的纯文本。"""
    out = []
    try:
        raw = open(path, "r", encoding="utf-8", errors="replace").read()
    except OSError:
        return out
    for m in _SVG_TEXT_RE.finditer(raw):
        open_tag, body, _close = m.groups()
        text = _unescape(_TAG_RE.sub("", body)).strip()
        amap = dict(_ATTR_RE.findall(open_tag))
        out.append({
            "attrs": open_tag,
            "x": amap.get("x", ""),
            "y": amap.get("y", ""),
            "text": text,
            "full": m.group(0),
            "font_family": amap.get("font-family", amap.get("font_family", "")),
            "font_size": amap.get("font-size", amap.get("font_size", "")),
            "text_anchor": amap.get("text-anchor", amap.get("text_anchor", "")),
        })
    return out


# --------------------------------------------------------------------------- #
# scan
# --------------------------------------------------------------------------- #
def _cmd_scan(args):
    case = _read_json(args.case)
    case_id = case.get("case_id") or case.get("id") or ""
    oc = case.get("output_contract") or case.get("output_contract_fields") or case.get("outputs") or []
    fields = sorted(oc.keys()) if isinstance(oc, dict) else [x for x in oc if isinstance(x, str)]
    work = args.work
    os.makedirs(work, exist_ok=True)
    _write_text(os.path.join(work, "case_id.txt"), str(case_id))
    _write_json(os.path.join(work, "contract.json"), {"case_id": str(case_id), "fields": fields})

    langs, bilingual = normalize_target_languages(case)
    # 字体要求提示（只从 case 读，绝不擅自决定）
    font_hint = None
    src = case.get("input") if isinstance(case.get("input"), dict) else {}
    for k in ("font_family", "font", "fonts", "font_size", "fontsize", "typeface"):
        if src.get(k):
            font_hint = {k: src[k]}
            break
    if font_hint is None and isinstance(case.get("task"), dict):
        for k in ("font_family", "font", "fonts", "font_size", "fontsize", "typeface"):
            if case["task"].get(k):
                font_hint = {k: case["task"][k]}
                break

    materials, svg_blocks, images = [], [], []
    input_dir = args.input if args.input else os.path.dirname(args.case)
    if os.path.isfile(input_dir):
        roots = [(os.path.dirname(input_dir) or ".", [os.path.basename(input_dir)])]
    else:
        roots = [(root, sorted(files)) for root, _dirs, files in os.walk(input_dir)]
    for root, files in roots:
        for fn in files:
            fp = os.path.abspath(os.path.join(root, fn))
            ext = os.path.splitext(fn)[1].lower()
            rel = os.path.relpath(fp, input_dir)
            size = os.path.getsize(fp) if os.path.exists(fp) else -1
            if ext in _SVG_EXTS:
                blocks = _svg_text_blocks(fp)
                svg_blocks.extend({"file": rel, "path": fp, **b} for b in blocks)
                materials.append({"file": rel, "path": fp, "type": "svg", "size": size,
                                  "text_count": len(blocks)})
            elif ext in _IMG_EXTS:
                images.append({"file": rel, "path": fp, "type": "image", "size": size,
                               "note": "栅格图：文字修正需 OCR/视觉定位后 PIL 叠字或调用生图模型"})
                materials.append({"file": rel, "path": fp, "type": "image", "size": size})

    extracted = {
        "case_id": str(case_id),
        "materials": materials,
        "svg_texts": svg_blocks,
        "images": images,
        "hint_target_languages": langs,
        "hint_bilingual": bilingual,
        "hint_font": font_hint,
        "output_contract_fields": fields,
        "note": "scan 零模型：确定性抽取矢量文本（含坐标/字体）与图片清单。原文↔译文映射由 Agent 依据 case 指定 target language 完成。",
    }
    _write_json(os.path.join(work, "extracted.json"), extracted)
    print(json.dumps({
        "case_id": case_id, "materials": len(materials),
        "svg_texts": len(svg_blocks), "images": len(images),
        "target_language_hint": langs, "bilingual": bilingual,
        "font_hint": font_hint, "contract_fields": len(fields),
    }, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# SVG 只改文字层（核心）
# --------------------------------------------------------------------------- #
_ESC = str.maketrans({"&": "&", "<": "<", ">": ">", '"': "&quot;", "'": "&apos;"})


def _esc(s):
    return str(s).translate(_ESC)


def _norm(s):
    """归一用于匹配：去所有空白（标签匹配不因换行/缩进误判）。"""
    return re.sub(r"\s+", "", str(s))


def _mask_text(svg):
    """把每个 <text>…</text> 整体替换为 <text/>，非文本元素保持不变。

    用于证明「只改了文字层」：mask(before) == mask(after) 当且仅当非文本字节零改动
    （字体属性变化发生在 <text> 内部，不破坏该证明）。
    """
    return _SVG_TEXT_RE.sub("<text/>", svg)


def _apply_font(open_tag, font_override):
    """把字体覆盖（如 font-family / font-size）合并进 <text> 开标签；已存在的同名属性被覆盖，其余保留。"""
    if not font_override or not isinstance(font_override, dict):
        return open_tag
    amap = dict(_ATTR_RE.findall(open_tag))
    applied = False
    for k, v in font_override.items():
        if not k or v in (None, ""):
            continue
        key = k.replace("_", "-")
        if key in ("font", "font-family", "fontfamily"):
            amap["font-family"] = str(v)
            applied = True
        elif key in ("font-size", "fontsize"):
            amap["font-size"] = str(v)
            applied = True
        elif key in ("font-weight", "fontweight", "font-style", "fontstyle"):
            amap[key] = str(v)
            applied = True
        else:
            amap[key] = str(v)
            applied = True
    if not applied:
        return open_tag
    # 重建开标签：<text 原属性（文档序）+ 覆盖属性>；重建发生在 <text> 内部，不影响掩码比对
    attrs = " ".join(f'{k}="{_esc(v)}"' for k, v in amap.items())
    return f"<text {attrs}>"


def _split_bilingual_text(text):
    """若文本含换行，返回多行列表；否则返回单行。用于 <tspan> 分行。"""
    return [ln for ln in str(text).split("\n")]


def _render_text_element(open_tag, text, x, y):
    """按需渲染 <text>：单行直接替换内容；多行用 <tspan> 分行。"""
    lines = _split_bilingual_text(text)
    if len(lines) == 1:
        return open_tag + _esc(lines[0]) + "</text>"
    # 多行：首行正文，后续行用 <tspan x=… dy=1.2em> 换行
    body = _esc(lines[0])
    for extra in lines[1:]:
        body += f'<tspan x="{_esc(x or "0")}" dy="1.2em">{_esc(extra)}</tspan>'
    return open_tag + body + "</text>"


def _replace_svg_text(raw, label_map, font_override=None, x_attr="x"):
    """手术式替换：仅 <text> 的文本内容改变，其余元素逐字节保留。

    label_map: {normalized_original: {"text": 替换文本}}。
    font_override: 可选，应用到命中标签的 <text> 开标签。
    """
    def _sub(m):
        open_tag, body, close = m.groups()
        plain = _norm(_unescape(_TAG_RE.sub("", body)))
        mapped = label_map.get(plain)
        if mapped is None:
            return m.group(0)
        amap = dict(_ATTR_RE.findall(open_tag))
        x = amap.get(x_attr, "")
        y = amap.get("y", "")
        new_open = _apply_font(open_tag, font_override) if font_override else open_tag
        return _render_text_element(new_open, mapped["text"], x, y)
    return _SVG_TEXT_RE.sub(_sub, raw)


# --------------------------------------------------------------------------- #
# 栅格图叠字（PIL，仅改文字层语义：底图不触碰）
# --------------------------------------------------------------------------- #
def _find_font_path(font_hint, size):
    """找可用字体：优先 case 指定，其次常见 CJK/通用字体。返回字体路径或 None。"""
    from matplotlib import font_manager
    candidates = []
    if isinstance(font_hint, dict):
        for v in font_hint.values():
            if isinstance(v, str) and v:
                candidates.append(v)
    candidates += ["Noto Sans CJK SC", "Noto Sans CJK", "WenQuanYi Zen Hei",
                   "SimHei", "Microsoft YaHei", "Arial Unicode MS", "DejaVu Sans"]
    for c in candidates:
        try:
            return font_manager.findfont(c, fallback_to_default=False)
        except Exception:  # noqa: BLE001
            continue
    try:
        return font_manager.findfont("DejaVu Sans")
    except Exception:  # noqa: BLE001
        return None


def _overlay_raster(img_path, replacements, out_path, font_hint=None):
    """在原栅格图上叠加文字层（底图不触碰）。返回 (ok, note)。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
        img = Image.open(img_path).convert("RGB")
        w, h = img.size
        draw = ImageDraw.Draw(img)
        font = None
        try:
            fp = _find_font_path(font_hint, max(10, int(h * 0.04)))
            if fp:
                font = ImageFont.truetype(fp, max(10, int(h * 0.04)))
        except Exception:  # noqa: BLE001
            font = None
        if font is None:
            try:
                font = ImageFont.load_default()
            except Exception:  # noqa: BLE001
                font = None
        for r in replacements:
            # 坐标兼容归一化(0~1)或像素
            x = r.get("x", 0.5)
            y = r.get("y", 0.5)
            try:
                px = float(x) * (w if 0 < float(x) <= 1 else 1)
            except (TypeError, ValueError):
                px = w / 2
            try:
                py = float(y) * (h if 0 < float(y) <= 1 else 1)
            except (TypeError, ValueError):
                py = h / 2
            text = str(r.get("text", ""))
            fill = r.get("fill", (0, 0, 0))
            if font is not None:
                draw.text((px, py), text, fill=fill, font=font)
            else:
                draw.text((px, py), text, fill=fill)
        img.save(out_path)
        return True, ""
    except Exception as exc:  # noqa: BLE001
        return False, f"栅格叠字失败: {exc}"


# --------------------------------------------------------------------------- #
# verify
# --------------------------------------------------------------------------- #
_INTERNAL = {"case_id", "source_figure", "labels", "target_languages", "touch_graphics",
             "sources", "uncertainty", "result", "bilingual", "font_override"}


def _output_versions(model):
    """返回需要产出的版本键列表：双语模式 = ['bilingual']，否则 = target_languages。"""
    langs = model.get("target_languages") or []
    if model.get("bilingual"):
        return ["bilingual"]
    return langs


def _artifacts(model):
    versions = _output_versions(model)
    src = model.get("source_figure") or {}
    base = os.path.splitext(os.path.basename(src.get("file", "figure")))[0]
    ext = ".png" if src.get("type") == "image" else ".svg"
    updated = [f"{base}_{v}{ext}" for v in versions]
    check_preview = {
        "target_languages": model.get("target_languages", []),
        "bilingual": bool(model.get("bilingual")),
        "labels": [
            {"id": lb.get("id"), "original": lb.get("original"),
             "position": lb.get("position", {}), "replacements": lb.get("replacements", {}),
             "source": lb.get("source", {})}
            for lb in model.get("labels", [])
        ],
        "files": [],
    }
    return {
        "updated_files": updated,
        "target_languages": model.get("target_languages", []),
        "label_check": check_preview,
        "summary": (f"修正 {len(model.get('labels', []))} 条文字标签，"
                    f"输出 {len(versions)} 个语言版本（{', '.join(versions) or '未指定'}）。"),
    }


def _derived_contract(model, artifacts):
    d = {}
    for k, v in model.items():
        if k not in _INTERNAL and k != "case_id":
            d[k] = v
    d.setdefault("updated_figures", artifacts["updated_files"])
    d.setdefault("updated_figure_files", artifacts["updated_files"])
    d.setdefault("label_check", artifacts["label_check"])
    d.setdefault("label_check_result", artifacts["label_check"])
    d.setdefault("labels_check", artifacts["label_check"])
    d.setdefault("target_languages", artifacts["target_languages"])
    d.setdefault("summary", artifacts["summary"])
    return d


def _verify(model, contract):
    failures, warnings = [], []
    fields = contract.get("fields", [])
    derived = _derived_contract(model, _artifacts(model))
    for m in missing_fields(derived, fields):
        failures.append(f"契约字段缺失/为空: {m}")
    versions = _output_versions(model)
    if not versions:
        failures.append("target_languages 为空（必须来自 case 指定，不得擅自翻译方向）")
    if model.get("touch_graphics"):
        failures.append("touch_graphics=true 违反红线：只许改文字层，不得改图形")
    labels = model.get("labels", [])
    if not labels:
        failures.append("labels 为空")
    for lb in labels:
        if not lb.get("original"):
            failures.append(f"label {lb.get('id')} 缺 original")
            continue
        repls = lb.get("replacements") or {}
        for v in versions:
            if v not in repls:
                failures.append(f"label '{lb['original']}' 缺版本 {v} 的替换文字")
                continue
            r = repls[v]
            if not r.get("text"):
                failures.append(f"label '{lb['original']}' 版本 {v} 替换文字为空")
            elif _norm(r["text"]) == _norm(lb["original"]) and r.get("changed"):
                warnings.append(f"label '{lb['original']}' 版本 {v} 标记 changed 但文本未变")
            if r.get("changed") and not r.get("note"):
                warnings.append(f"label '{lb['original']}' 版本 {v} 改动缺 note 说明")
    return len(failures), len(warnings), failures, warnings


def _cmd_verify(args):
    model = _read_json(args.input)
    contract = _read_json(os.path.join(args.work, "contract.json"))
    fail, warn, failures, warnings = _verify(model, contract)
    print(json.dumps({"fail_count": fail, "warn_count": warn,
                      "failures": failures, "warnings": warnings}, ensure_ascii=False))
    return 1 if fail else 0


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #
def _cmd_export(args):
    model = _read_json(args.input)
    contract = _read_json(os.path.join(args.work, "contract.json"))
    out = args.output
    os.makedirs(out, exist_ok=True)
    versions = _output_versions(model)
    src = model.get("source_figure") or {}
    src_path = src.get("path")
    if not src_path:
        src_path = os.path.join(args.work, src.get("file", ""))
    labels = model.get("labels", [])
    font_override = model.get("font_override")
    updated_files = []
    label_check_files = []

    for v in versions:
        label_map = {}
        for lb in labels:
            r = (lb.get("replacements") or {}).get(v, {})
            label_map[_norm(lb["original"])] = {"text": r.get("text", lb["original"])}
        base = os.path.splitext(os.path.basename(src.get("file", "figure")))[0]
        src_type = src.get("type") or (
            "image" if os.path.splitext(src_path)[1].lower() in _IMG_EXTS else "svg")
        if src_type == "svg" and os.path.exists(src_path):
            raw = open(src_path, "r", encoding="utf-8", errors="replace").read()
            masked_before = _mask_text(raw)
            updated = _replace_svg_text(raw, label_map, font_override=font_override)
            masked_after = _mask_text(updated)
            graphics_unchanged = masked_before == masked_after
            out_name = f"{base}_{v}.svg"
            _write_text(os.path.join(out, out_name), updated)
            updated_files.append(out_name)
            label_check_files.append({
                "language": v, "file": out_name,
                "text_layer_only": graphics_unchanged,
                "graphics_unchanged_evidence": "textlayer_mask_identity" if graphics_unchanged else "diff",
            })
        elif src_type == "image" and os.path.exists(src_path):
            out_name = f"{base}_{v}.png"
            repls = []
            for lb in labels:
                r = (lb.get("replacements") or {}).get(v, {})
                pos = lb.get("position") or {}
                repls.append({"x": pos.get("x", 0.5), "y": pos.get("y", 0.5),
                              "text": r.get("text", lb["original"]),
                              "fill": pos.get("fill", (0, 0, 0))})
            ok, note = _overlay_raster(src_path, repls, os.path.join(out, out_name),
                                       font_hint=font_override or model.get("font_hint"))
            if ok:
                updated_files.append(out_name)
            else:
                partial(model, note)
            label_check_files.append({
                "language": v, "file": out_name,
                "text_layer_only": True,
                "graphics_unchanged_evidence": "底图未触碰，仅叠加文字层",
            })
        else:
            partial(model, f"源图不可读或类型未知: {src_path}")

    # 标签核对结果（原文↔译文↔位置）
    check_labels = []
    for lb in labels:
        repls = {}
        for v in versions:
            r = (lb.get("replacements") or {}).get(v, {})
            repls[v] = {"text": r.get("text", ""), "changed": bool(r.get("changed")),
                        "note": r.get("note", "")}
        check_labels.append({"id": lb.get("id"), "original": lb.get("original"),
                             "position": lb.get("position", {}), "replacements": repls,
                             "source": lb.get("source", {})})
    check = {"target_languages": model.get("target_languages", []),
             "bilingual": bool(model.get("bilingual")),
             "labels": check_labels, "files": label_check_files}
    _write_json(os.path.join(out, "label_check.json"), check)

    artifacts = {
        "updated_files": updated_files,
        "target_languages": model.get("target_languages", []),
        "label_check": check,
        "summary": f"修正 {len(labels)} 条文字标签，输出 {len(updated_files)} 个语言版本文件。",
    }
    derived = _derived_contract(model, artifacts)
    result = dict(model.get("result", {}))
    result.update(derived)
    result["case_id"] = contract.get("case_id", "")
    result["sources"] = model.get("sources", []) or sorted({
        (s.get("source") or {}).get("file", "") for s in labels if s.get("source")} - {""})
    result["uncertainty"] = list(model.get("uncertainty", []))
    if not result.get("status"):
        result["status"] = "partial" if (model.get("uncertainty") or not updated_files) else "ok"
    finalize(result, (contract.get("case_id", ""), contract.get("fields", [])), out)
    print(json.dumps({"updated_files": updated_files, "labels": len(labels),
                      "label_check": os.path.join(out, "label_check.json")}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# selftest
# --------------------------------------------------------------------------- #
def _run_case(work, case_dir, case, svg_src, model):
    """内部辅助：跑 scan→verify→export 并返回 (result, label_check, output_dir)。"""
    _write_json(os.path.join(case_dir, "case.json"), case)
    os.makedirs(os.path.join(case_dir, "materials"), exist_ok=True)
    _write_text(os.path.join(case_dir, "materials", "fig1.svg"), svg_src)
    scan_args = argparse.Namespace(case=os.path.join(case_dir, "case.json"),
                                   input=os.path.join(case_dir, "materials"), work=work)
    assert _cmd_scan(scan_args) == 0, "scan 失败"
    model_path = _write_json(os.path.join(work, "label_model.json"), model)
    ver_args = argparse.Namespace(input=model_path, work=work)
    assert _cmd_verify(ver_args) == 0, "verify 失败"
    out_dir = os.path.join(work, "output")
    exp_args = argparse.Namespace(input=model_path, work=work, output=out_dir)
    assert _cmd_export(exp_args) == 0, "export 失败"
    return _read_json(os.path.join(out_dir, "result.json")), \
        _read_json(os.path.join(out_dir, "label_check.json")), out_dir


def _selftest(args):
    work = args.work
    os.makedirs(work, exist_ok=True)

    # ---- 案例 1：错别字修正，出独立 en/zh 两个语言版本 ----
    case1_dir = os.path.join(work, "mock_separate")
    case1 = {
        "case_id": "demo-text-f2630d48-separate",
        "output_contract": ["updated_figures", "label_check", "summary"],
        "input": {"description": "修正图中文字并出中英两个版本", "target_language": ["en", "zh"]},
    }
    svg1 = ('<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" '
            'width="800" height="500">\n'
            '<rect x="10" y="10" width="780" height="480" fill="#fff" stroke="#000"/>\n'
            '<path d="M 100 200 L 700 200" stroke="#000"/>\n'
            '<text x="100" y="250" font-size="20">EGFR 受休</text>\n'
            '<text x="600" y="250" font-size="20">AKT</text>\n'
            '</svg>\n')
    model1 = {
        "case_id": "demo-text-f2630d48-separate",
        "target_languages": ["en", "zh"],
        "bilingual": False,
        "source_figure": {"file": "materials/fig1.svg",
                          "path": os.path.join(case1_dir, "materials", "fig1.svg"),
                          "type": "svg"},
        "labels": [
            {"id": "t1", "original": "EGFR 受休", "position": {"x": "100", "y": "250"},
             "replacements": {
                 "en": {"text": "EGFR receptor", "changed": True, "note": "修正错别字 受休→受体"},
                 "zh": {"text": "EGFR 受体", "changed": True, "note": "修正错别字 受休→受体"},
             },
             "source": {"file": "materials/fig1.svg", "quote": "EGFR 受休"}},
            {"id": "t2", "original": "AKT", "position": {"x": "600", "y": "250"},
             "replacements": {"en": {"text": "AKT", "changed": False},
                              "zh": {"text": "AKT", "changed": False}},
             "source": {"file": "materials/fig1.svg", "quote": "AKT"}},
        ],
        "touch_graphics": False,
        "sources": ["materials/fig1.svg"],
        "uncertainty": [],
    }
    r1, lc1, out1 = _run_case(work, case1_dir, case1, svg1, model1)
    assert r1["status"] in ("ok", "partial")
    for f in case1["output_contract"]:
        assert r1.get(f) not in (None, "", [], {}), f"契约字段 {f} 未覆盖"
    en_svg = open(os.path.join(out1, "fig1_en.svg"), encoding="utf-8").read()
    zh_svg = open(os.path.join(out1, "fig1_zh.svg"), encoding="utf-8").read()
    assert "EGFR receptor" in en_svg and "受休" not in en_svg, "英文替换失败"
    assert "EGFR 受体" in zh_svg and "受休" not in zh_svg, "中文替换失败"
    assert '<rect x="10"' in en_svg and 'd="M 100 200' in en_svg, "图形元素被改动"
    assert lc1["files"][0]["text_layer_only"] is True, "只改文字层证据缺失"
    assert lc1["files"][1]["text_layer_only"] is True, "只改文字层证据缺失"

    # ---- 案例 2：中英双语（单个图合并两种语言，分行显示）----
    case2_dir = os.path.join(work, "mock_bilingual")
    case2 = {
        "case_id": "demo-text-f2630d48-bilingual",
        "output_contract": ["updated_figures", "label_check", "summary"],
        "input": {"description": "出中英双语版本", "target_language": "bilingual"},
    }
    svg2 = ('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500">\n'
            '<circle cx="400" cy="200" r="80" fill="#ccc"/>\n'
            '<text x="100" y="250" font-size="20">线粒体</text>\n'
            '</svg>\n')
    model2 = {
        "case_id": "demo-text-f2630d48-bilingual",
        "target_languages": ["zh", "en"],
        "bilingual": True,
        "source_figure": {"file": "materials/fig1.svg",
                          "path": os.path.join(case2_dir, "materials", "fig1.svg"),
                          "type": "svg"},
        "labels": [
            {"id": "t1", "original": "线粒体", "position": {"x": "100", "y": "250"},
             "replacements": {"bilingual": {"text": "线粒体\nMitochondria", "changed": True,
                                            "note": "按中英对照表出双语"}},
             "source": {"file": "materials/fig1.svg", "quote": "线粒体"}},
        ],
        "touch_graphics": False,
        "sources": ["materials/fig1.svg"],
        "uncertainty": [],
    }
    r2, lc2, out2 = _run_case(work, case2_dir, case2, svg2, model2)
    assert r2["status"] in ("ok", "partial")
    bi_svg = open(os.path.join(out2, "fig1_bilingual.svg"), encoding="utf-8").read()
    assert "线粒体" in bi_svg and "Mitochondria" in bi_svg, "双语替换失败"
    assert '<circle cx="400"' in bi_svg, "circle 图形被改动"
    assert lc2["files"][0]["text_layer_only"] is True, "双语只改文字层证据缺失"

    print(json.dumps({
        "selftest": "PASS",
        "cases": ["separate-en-zh", "bilingual"],
        "contract_fields": case1["output_contract"],
        "files1": sorted(os.listdir(out1)),
        "files2": sorted(os.listdir(out2)),
    }, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main(argv):
    ap = argparse.ArgumentParser(description="G04 文字修正·双语脚本")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("scan", "verify", "export"):
        sp = sub.add_parser(name)
        sp.add_argument("--case", default=None)
        sp.add_argument("--input", default=None)
        sp.add_argument("--work", default=None)
        sp.add_argument("--output", default=None)
    sp = sub.add_parser("selftest")
    sp.add_argument("--work", default=None)
    args = ap.parse_args(argv)
    args.work = _resolve(getattr(args, "work", None), "WORK_DIR",
                         os.path.join(HERE, "..", "..", "work"))
    args.output = _resolve(getattr(args, "output", None), "OUT_DIR",
                           os.path.join(HERE, "..", "..", "output"))
    args.case = getattr(args, "case", None) or os.environ.get("CASE_PATH")
    args.input = getattr(args, "input", None) or os.environ.get("MATERIAL_DIR")
    if args.cmd == "scan":
        if not args.case:
            print("scan 需要 --case", file=sys.stderr)
            return 2
        return _cmd_scan(args)
    if args.cmd == "verify":
        if not args.input:
            print("verify 需要 --input", file=sys.stderr)
            return 2
        return _cmd_verify(args)
    if args.cmd == "export":
        if not args.input:
            print("export 需要 --input", file=sys.stderr)
            return 2
        return _cmd_export(args)
    if args.cmd == "selftest":
        return _selftest(args)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
