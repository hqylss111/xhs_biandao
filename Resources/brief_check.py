#!/usr/bin/env python3
"""只读核对稿件和本轮商单材料。必讲可用同义短语数组，数字须带原单位和限定词。"""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path


FIELDS = ("产品", "目标", "必讲", "禁讲", "已核数字", "待核数字", "本人已确认", "待实测")
VALUE = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
UNIT = (r"(?:%|‰|ppm|ml|mg|kg|μg|μl|g|l|cm|mm|min|h|s|°c|毫升|毫克|微克|克|升|"
        r"元|块钱|块|折|倍|成|片|瓶|支|盒|袋|套|次|人|秒钟?|分钟|小时|天|日|周|个月|月|年)"
        r"(?:/(?:片|瓶|支|盒|人|天|次|ml|g))?")
QUANTITY = rf"{VALUE}(?:{UNIT})?"
NUMBER = re.compile(
    rf"(?:不超过|不低于|超过|高于|低于|至少|至多|最多|最高|最低|高达|大约|约|近|超|[<>≤≥¥$])?"
    rf"{QUANTITY}(?:[-–—~〜至到]{QUANTITY})?(?:以上|以下|左右|以内|\+)?"
)
PLACEHOLDER = re.compile(r"待实测|待确认|待核实?|待补|待拍|待定|占位|[xX]{2,}|[?？]{2,}")
PROMO = re.compile(r"绝对|百分百|(?<![\d.])100%|保证有效|根治|零刺激|永久|立刻见效|全网最低|闭眼冲|"
                   r"必买|赶紧下单|库存不多|错过再等|无广|没收钱")
EXPERIENCE = re.compile(r"亲测|我刚|我用|我敷|我贴|我试|我第一次|回购|空瓶|揭下|揭后|洗后|第二天|隔天")


def compact(text):
    # 中文逗号是分句标点，不能把「25，130元」归并成千分位。
    text = unicodedata.normalize("NFKC", text.replace("，", "、")).lower()
    text = re.sub(r"(?<=\d)\s+(?=\d)|(?<=\d),\s+(?=\d)", "、", text)
    return re.sub(r"\s+", "", text)


def number_key(raw):
    # 只统一两个数之间的连接符，保留「至少」「以上」等限定。
    return re.sub(r"(?<=\S)[–—~〜至到](?=\d)", "-", raw)


def marked(text):
    # 在字面短语里也要匹配完整数字，避免「30元」命中「130元」或「30元以上」。
    return NUMBER.sub(lambda m: "〈" + number_key(m[0]) + "〉", compact(text))


def phrases(values, field):
    if not isinstance(values, list) or any(not isinstance(s, str) or not s.strip() for s in values):
        raise ValueError(f"{field}须为非空短语组成的数组，明确没有可用 []")
    return [s.strip() for s in values]


def check(data):
    if not isinstance(data, dict) or not isinstance(data.get("稿件"), str) or not data["稿件"].strip():
        raise ValueError("输入须为含非空稿件字符串的 JSON 对象")
    for key in ("产品", "目标"):
        if data.get(key) is not None and not isinstance(data[key], str):
            raise ValueError(f"{key}须为字符串")
    unknown = [k for k in FIELDS if data.get(k) is None or
               (isinstance(data[k], str) and not data[k].strip())]
    items = {key: phrases(data[key], key) if key not in unknown else []
             for key in ("禁讲", "已核数字", "待核数字", "本人已确认", "待实测")}
    product = (data.get("产品") or "").strip()
    names = ([product] if product else []) + phrases(data.get("产品别名", []), "产品别名")
    goal = (data.get("目标") or "").strip()
    text = compact(data["稿件"])
    script = marked(text)

    def hits(options):
        return [s for s in options if marked(s) in script]

    required = [] if "必讲" in unknown else data["必讲"]
    if not isinstance(required, list):
        raise ValueError("必讲须为短语或同义短语组组成的数组")
    found, missing = [], []
    for entry in required:
        group = phrases(entry if isinstance(entry, list) else [entry], "必讲")
        if not group:
            raise ValueError("必讲同义短语组不能为空")
        match = hits(group)
        if match:
            found.append(match[0])
        else:
            missing.append(" / ".join(group))

    def quantities(key):
        result = {}
        for value in items[key]:
            raw = compact(value)
            if not NUMBER.fullmatch(raw):
                raise ValueError(f"{key}每项只写一个数值或区间，保留单位和限定词")
            result[number_key(raw)] = value
        return result

    approved, pending = quantities("已核数字"), quantities("待核数字")
    seen = {number_key(m[0]): m[0] for m in NUMBER.finditer(text)}
    numbers = {
        "已核命中": [v for k, v in seen.items() if k in approved and k not in pending],
        "待核命中": [v for k, v in seen.items() if k in pending],
        "未列明或写法有别": [v for k, v in seen.items() if k not in approved and k not in pending],
        "待核未写入": [v for k, v in pending.items() if k not in seen],
        "两份清单冲突": [v for k, v in pending.items() if k in approved],
    }
    facts = {marked(s) for s in items["本人已确认"]}
    clauses = re.split(r"[，。！？；,!?;\n]", data["稿件"])
    review = [s.strip() for s in clauses if EXPERIENCE.search(s) and marked(s) not in facts]
    if goal in ("进店", "外溢", "外溢进店", "进店量", "进店人数", "外溢进店量", "外溢进店人数"):
        purpose = "外溢：看完还想进店查哪件事？哪句真实体验给了理由？发布后按同口径复核，进店不代表成交。"
    elif goal:
        purpose = f"本轮目标为{goal}。哪一段支持这个目标？发布后用哪个同口径指标复核？"
    else:
        purpose = "目标未知。先看本轮想让观众记住什么、做什么，再选择复核指标。"
    return {
        "未知项": unknown,
        "未识别字段": [k for k in data if k not in (*FIELDS, "稿件", "产品别名")],
        "产品命中": next(iter(hits(names)), None),
        "必讲命中": found, "必讲未命中": missing, "禁讲命中": hits(items["禁讲"]),
        "数字核对": numbers,
        "本人已确认命中": hits(items["本人已确认"]),
        "待实测命中": hits(items["待实测"]),
        "体验片段需对照原话": list(dict.fromkeys(review)),
        "稿内待补标记": list(dict.fromkeys(PLACEHOLDER.findall(text))),
        "强推或承诺待复查": list(dict.fromkeys(PROMO.findall(text))),
        "人工核对": [
            "字面命中也要检查否定和上下文。核对产品版本、品牌原文、数字的对照物与测试条件。",
            "逐句对照本人确认的经历，尤其是改写、比较和使用后的结果。待核或待实测内容暂留稿外。",
            "创意：换个品名还能原样照念吗？哪一镜能回答观众最在意的问题？",
            "自然度：通读计时，删掉强推和重复解释，保留自己会说的具体感受。",
            purpose,
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", default="-", help="JSON 文件，缺省或 - 读取标准输入")
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
        result = check(json.loads(raw))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
